"""Run execution, workbench views and attachment delivery."""

import json
import re
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Query, Response

from sopforge.api.deps import Services
from sopforge.api.schemas import (
    ApprovalInboxItem,
    ArtifactDetail,
    ArtifactMeta,
    DAGPlanDTO,
    ResumeRunRequest,
    RunDetailResponse,
    RunSummary,
    StartRunRequest,
    StepCountSummary,
)
from sopforge.blueprints import get_sample_inputs
from sopforge.domain.models import (
    ApprovalTicket,
    RunRecord,
    RunStatus,
    StepExecution,
    WorkflowSpec,
)
from sopforge.executors import HumanApprovalExecutor
from sopforge.executors._values import structured
from sopforge.storage import Storage

router = APIRouter(tags=["runs"])


def run_summaries(
    storage: Storage,
    *,
    status: RunStatus | None = None,
    workflow_id: str | None = None,
    limit: int | None = None,
    run_id: str | None = None,
) -> list[RunSummary]:
    # Project only the fields needed for listings and analytics. In particular, avoid
    # loading every run's context, step payloads and artifact bodies into memory.
    with storage.db.lock:
        rows = storage.db.connection.execute(
            """WITH selected AS (
                   SELECT run_id, workflow_id, status, total_cost_usd, budget_usd, error,
                          reviewer_comment, workflow_spec_json, created_at, updated_at
                   FROM runs
                   WHERE (:status IS NULL OR status = :status)
                     AND (:workflow_id IS NULL OR workflow_id = :workflow_id)
                     AND (:run_id IS NULL OR run_id = :run_id)
                   ORDER BY created_at DESC, rowid DESC LIMIT :limit
               )
               SELECT r.*, json_extract(COALESCE(r.workflow_spec_json, w.spec_json), '$.name')
                          AS workflow_name,
                      json_extract(COALESCE(r.workflow_spec_json, w.spec_json), '$.category')
                          AS workflow_category,
                      json_extract(COALESCE(r.workflow_spec_json, w.spec_json),
                                   '$.estimated_manual_minutes') AS estimated_manual_minutes,
                      json_array_length(COALESCE(r.workflow_spec_json, w.spec_json), '$.steps')
                          AS planned,
                      COUNT(s.step_id) AS executed,
                      TOTAL(s.status = 'running') AS running,
                      TOTAL(s.status = 'pending') AS pending,
                      TOTAL(s.status = 'waiting_approval') AS waiting_approval,
                      TOTAL(s.status = 'succeeded') AS succeeded,
                      TOTAL(s.status = 'failed') AS failed,
                      TOTAL(s.status = 'skipped') AS skipped,
                      TOTAL(s.status = 'cancelled') AS cancelled,
                      COALESCE(SUM(s.tokens_used), 0) AS total_tokens,
                      (SELECT COUNT(*) FROM artifacts WHERE run_id = r.run_id) AS artifact_count,
                      (SELECT COUNT(*) FROM approval_tickets
                       WHERE run_id = r.run_id AND status = 'pending') AS pending_approvals_count
               FROM selected r JOIN workflows w USING (workflow_id)
               LEFT JOIN step_executions s ON s.run_id = r.run_id
               GROUP BY r.run_id ORDER BY r.created_at DESC""",
            {"status": status, "workflow_id": workflow_id, "run_id": run_id, "limit": limit or -1},
        ).fetchall()
    result = []
    for row in rows:
        counts = StepCountSummary(
            total=max(row["planned"], row["executed"]),
            pending=row["pending"] + max(0, row["planned"] - row["executed"]),
            running=row["running"],
            waiting_approval=row["waiting_approval"],
            succeeded=row["succeeded"],
            failed=row["failed"],
            skipped=row["skipped"],
            cancelled=row["cancelled"],
        )
        result.append(RunSummary(**dict(row), step_counts=counts))
    return result


def inbox_item(
    ticket: ApprovalTicket, workflow: WorkflowSpec, execution: StepExecution | None
) -> ApprovalInboxItem:
    spec = next((s for s in workflow.steps if s.id == ticket.step_id), None)
    config = execution.resolved_config if execution else {}
    return ApprovalInboxItem(
        **ticket.model_dump(),
        workflow_id=workflow.id,
        workflow_name=workflow.name,
        step_name=spec.name if spec else ticket.step_id,
        allow_edit=HumanApprovalExecutor.allows_edit(config),
        checklist=[str(item) for item in structured(config.get("checklist", []))],
    )


def _artifact_metadata(storage: Storage, run_id: str) -> list[ArtifactMeta]:
    with storage.db.lock:
        rows = storage.db.connection.execute(
            """SELECT artifact_id, run_id, step_id, name, mime_type, metadata_json, created_at
               FROM artifacts WHERE run_id = ? ORDER BY created_at, rowid""",
            (run_id,),
        ).fetchall()
    return [ArtifactMeta(**dict(row), metadata=json.loads(row["metadata_json"])) for row in rows]


def run_detail(storage: Storage, run: RunRecord) -> RunDetailResponse:
    workflow = storage.get_run_workflow(run.run_id)
    dag = DAGPlanDTO.for_workflow(workflow)
    steps = {s.step_id: s for s in storage.list_step_executions(run.run_id)}
    approvals = [
        inbox_item(ticket, workflow, steps.get(ticket.step_id))
        for ticket in storage.list_approval_tickets(run.run_id)
    ]
    return RunDetailResponse(
        run=run_summaries(storage, run_id=run.run_id)[0],
        inputs=run.inputs,
        workflow=workflow,
        dag=dag,
        # A later blueprint edit can remove an already executed step from the DAG.
        steps=list(steps.values()),
        approvals=approvals,
        artifacts=_artifact_metadata(storage, run.run_id),
        events=storage.list_audit_events(run.run_id),
    )


@router.get("/runs")
def list_runs(
    services: Services,
    status: RunStatus | None = None,
    workflow_id: str | None = None,
    limit: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> list[RunSummary]:
    return run_summaries(services.storage, status=status, workflow_id=workflow_id, limit=limit)


@router.post("/runs", status_code=201)
async def start_run(request: StartRunRequest, services: Services) -> RunDetailResponse:
    workflow = services.storage.get_workflow(request.workflow_id)
    inputs = get_sample_inputs(workflow.id) if request.use_sample else {}
    inputs.update(request.inputs)
    run = await services.runner.start_run(workflow, inputs)
    return run_detail(services.storage, run)


@router.get("/runs/{run_id}")
def get_run(run_id: str, services: Services) -> RunDetailResponse:
    return run_detail(services.storage, services.storage.get_run(run_id))


@router.post("/runs/{run_id}/resume")
async def resume_run(
    run_id: str, services: Services, request: ResumeRunRequest | None = None
) -> RunDetailResponse:
    workflow = services.storage.get_run_workflow(run_id)
    run = await services.runner.resume_run(
        run_id, workflow, request.extra_context if request else None
    )
    return run_detail(services.storage, run)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: str, services: Services) -> RunDetailResponse:
    return run_detail(services.storage, await services.runner.cancel_run(run_id))


@router.get("/runs/{run_id}/artifacts")
def list_artifacts(run_id: str, services: Services) -> list[ArtifactMeta]:
    services.storage.get_run(run_id)
    return _artifact_metadata(services.storage, run_id)


@router.get("/artifacts/{artifact_id}")
def get_artifact(artifact_id: str, services: Services) -> ArtifactDetail:
    return ArtifactDetail.model_validate(
        services.storage.get_artifact(artifact_id), from_attributes=True
    )


def _attachment(name: str) -> str:
    # Use a quoted ASCII fallback and RFC 5987 encoding for non-ASCII names.
    clean = re.sub(r"[^\w .()-]", "_", name).replace("..", "_").strip(" .") or "artifact"
    fallback = re.sub(r"[^a-zA-Z0-9 ._()-]", "_", clean)
    disposition = f'attachment; filename="{fallback}"'
    if clean != fallback:
        disposition += f"; filename*=UTF-8''{quote(clean, safe='')}"
    return disposition


@router.get("/artifacts/{artifact_id}/download", response_class=Response)
def download_artifact(artifact_id: str, services: Services) -> Response:
    artifact = services.storage.get_artifact(artifact_id)
    mime = artifact.mime_type.partition(";")[0].strip().lower()
    if not re.fullmatch(r"[a-z0-9.+_-]+/[a-z0-9.+_-]+", mime):
        mime = "application/octet-stream"
    headers = {
        "Content-Disposition": _attachment(artifact.name),
        "X-Content-Type-Options": "nosniff",
    }
    if mime == "text/html":
        headers["Content-Security-Policy"] = "sandbox"
    content = artifact.content
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, allow_nan=False)
    return Response(content, media_type=mime, headers=headers)
