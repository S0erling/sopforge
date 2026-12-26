"""Parameterized SQLite repository facade."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sopforge.domain.errors import ResourceNotFoundError, WorkflowValidationError
from sopforge.domain.models import (
    ApprovalStatus,
    ApprovalTicket,
    ArtifactRecord,
    AuditEvent,
    RunRecord,
    RunStatus,
    SourceSnapshot,
    StepExecution,
    StepStatus,
    WorkflowSpec,
)

from .database import Database


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    return json.loads(value)


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class Storage:
    """Synchronous storage facade. Its methods are short and lock the connection."""

    def __init__(
        self,
        database: Database | str | Path = "sopforge.db",
        *,
        db_path: str | Path | None = None,
    ) -> None:
        if db_path is not None:
            database = db_path
        self.db = database if isinstance(database, Database) else Database(database)
        self._transaction_depth = 0
        self._transaction_failed = False

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Storage:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[Storage]:
        """Run nested storage operations in one commit or rollback boundary."""

        with self.db.lock:
            outermost = self._transaction_depth == 0
            if outermost:
                self.db.connection.execute("BEGIN")
                self._transaction_failed = False
            self._transaction_depth += 1
            try:
                yield self
            except Exception:
                self._transaction_failed = True
                raise
            finally:
                self._transaction_depth -= 1
                if outermost:
                    if self._transaction_failed:
                        self.db.connection.rollback()
                    else:
                        self.db.connection.commit()
                    self._transaction_failed = False

    def _execute(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        with self.db.lock:
            cursor = self.db.connection.execute(sql, params)
            if self._transaction_depth == 0:
                self.db.connection.commit()
            return cursor

    def save_workflow(self, workflow: WorkflowSpec) -> None:
        now = datetime.now(UTC).isoformat()
        self._execute(
            """INSERT INTO workflows (workflow_id, version, spec_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(workflow_id) DO UPDATE SET version=excluded.version,
                 spec_json=excluded.spec_json, updated_at=excluded.updated_at""",
            (workflow.id, workflow.version, _json(workflow.model_dump(mode="json")), now, now),
        )

    def get_workflow(self, workflow_id: str) -> WorkflowSpec:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT spec_json FROM workflows WHERE workflow_id = ?", (workflow_id,)
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError(f"Workflow '{workflow_id}' was not found")
        return WorkflowSpec.model_validate(_load(row["spec_json"]))

    def get_run_workflow(self, run_id: str) -> WorkflowSpec:
        run = self.get_run(run_id)
        if run.workflow_snapshot is not None:
            return run.workflow_snapshot
        return self.get_workflow(run.workflow_id)

    def claim_run_execution(
        self, run_id: str, expected_statuses: list[RunStatus] | tuple[RunStatus, ...]
    ) -> bool:
        statuses = tuple(status.value for status in expected_statuses)
        if not statuses:
            return False
        placeholders = ", ".join("?" for _ in statuses)
        cursor = self._execute(
            f"UPDATE runs SET status = ?, updated_at = ? "
            f"WHERE run_id = ? AND status IN ({placeholders})",
            (RunStatus.RUNNING.value, datetime.now(UTC).isoformat(), run_id, *statuses),
        )
        return cursor.rowcount == 1

    def list_workflows(self) -> list[WorkflowSpec]:
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT spec_json FROM workflows ORDER BY workflow_id"
            ).fetchall()
        return [WorkflowSpec.model_validate(_load(row["spec_json"])) for row in rows]

    def delete_workflow(self, workflow_id: str) -> None:
        self._execute("DELETE FROM workflows WHERE workflow_id = ?", (workflow_id,))

    def create_run(self, run: RunRecord) -> RunRecord:
        self._execute(
            """INSERT INTO runs
               (run_id, workflow_id, status, inputs_json, budget_usd, total_cost_usd,
                context_json, error, reviewer_comment, workflow_spec_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.run_id,
                run.workflow_id,
                run.status.value,
                _json(run.inputs),
                run.budget_usd,
                run.total_cost_usd,
                _json(run.context),
                run.error,
                run.reviewer_comment,
                _json(run.workflow_snapshot.model_dump(mode="json"))
                if run.workflow_snapshot is not None
                else None,
                run.created_at.isoformat(),
                run.updated_at.isoformat(),
            ),
        )
        return run

    def get_run(self, run_id: str) -> RunRecord:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT * FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError(f"Run '{run_id}' was not found")
        return RunRecord(
            run_id=row["run_id"],
            workflow_id=row["workflow_id"],
            status=RunStatus(row["status"]),
            inputs=_load(row["inputs_json"], {}),
            budget_usd=row["budget_usd"],
            total_cost_usd=row["total_cost_usd"],
            context=_load(row["context_json"], {}),
            error=row["error"],
            reviewer_comment=row["reviewer_comment"],
            workflow_snapshot=(
                WorkflowSpec.model_validate(_load(row["workflow_spec_json"]))
                if row["workflow_spec_json"] is not None
                else None
            ),
            created_at=_dt(row["created_at"]),
            updated_at=_dt(row["updated_at"]),
        )

    def update_run(self, run: RunRecord) -> RunRecord:
        self._execute(
            """UPDATE runs SET status=?, inputs_json=?, budget_usd=?, total_cost_usd=?,
               context_json=?, error=?, reviewer_comment=?, workflow_spec_json=?, updated_at=?
               WHERE run_id=?""",
            (
                run.status.value,
                _json(run.inputs),
                run.budget_usd,
                run.total_cost_usd,
                _json(run.context),
                run.error,
                run.reviewer_comment,
                _json(run.workflow_snapshot.model_dump(mode="json"))
                if run.workflow_snapshot is not None
                else None,
                run.updated_at.isoformat(),
                run.run_id,
            ),
        )
        return run

    def patch_run(self, run_id: str, **changes: Any) -> RunRecord:
        run = self.get_run(run_id)
        changes["updated_at"] = datetime.now(UTC)
        updated = run.model_copy(update=changes)
        return self.update_run(updated)

    def list_runs(self, workflow_id: str | None = None) -> list[RunRecord]:
        with self.db.lock:
            if workflow_id is None:
                rows = self.db.connection.execute(
                    "SELECT run_id FROM runs ORDER BY created_at"
                ).fetchall()
            else:
                rows = self.db.connection.execute(
                    "SELECT run_id FROM runs WHERE workflow_id = ? ORDER BY created_at",
                    (workflow_id,),
                ).fetchall()
        return [self.get_run(row["run_id"]) for row in rows]

    def delete_run(self, run_id: str) -> None:
        self._execute("DELETE FROM runs WHERE run_id = ?", (run_id,))

    def upsert_step_execution(self, execution: StepExecution) -> StepExecution:
        self._execute(
            """INSERT INTO step_executions
               (run_id, step_id, status, attempt, idempotency_key, resolved_config_json,
                input_json, output_json, error, tokens_used, cost_usd, started_at, finished_at,
                reviewer_comment)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(run_id, step_id) DO UPDATE SET status=excluded.status,
                 attempt=excluded.attempt, idempotency_key=excluded.idempotency_key,
                 resolved_config_json=excluded.resolved_config_json, input_json=excluded.input_json,
                 output_json=excluded.output_json, error=excluded.error,
                 tokens_used=excluded.tokens_used,
                 cost_usd=excluded.cost_usd, started_at=excluded.started_at,
                 finished_at=excluded.finished_at,
                 reviewer_comment=excluded.reviewer_comment""",
            (
                execution.run_id,
                execution.step_id,
                execution.status.value,
                execution.attempt,
                execution.idempotency_key,
                _json(execution.resolved_config),
                _json(execution.input),
                _json(execution.output) if execution.output is not None else None,
                execution.error,
                execution.tokens_used,
                execution.cost_usd,
                execution.started_at.isoformat() if execution.started_at else None,
                execution.finished_at.isoformat() if execution.finished_at else None,
                execution.reviewer_comment,
            ),
        )
        return execution

    def get_step_execution(self, run_id: str, step_id: str) -> StepExecution | None:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT * FROM step_executions WHERE run_id = ? AND step_id = ?", (run_id, step_id)
            ).fetchone()
        return self._step_from_row(row) if row else None

    def list_step_executions(self, run_id: str) -> list[StepExecution]:
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT * FROM step_executions WHERE run_id = ? ORDER BY rowid", (run_id,)
            ).fetchall()
        return [self._step_from_row(row) for row in rows]

    @staticmethod
    def _step_from_row(row: Any) -> StepExecution:
        return StepExecution(
            run_id=row["run_id"],
            step_id=row["step_id"],
            status=StepStatus(row["status"]),
            attempt=row["attempt"],
            idempotency_key=row["idempotency_key"],
            resolved_config=_load(row["resolved_config_json"], {}),
            input=_load(row["input_json"], {}),
            output=_load(row["output_json"]),
            error=row["error"],
            tokens_used=row["tokens_used"],
            cost_usd=row["cost_usd"],
            started_at=_dt(row["started_at"]),
            finished_at=_dt(row["finished_at"]),
            reviewer_comment=row["reviewer_comment"],
        )

    def create_approval_ticket(self, ticket: ApprovalTicket) -> ApprovalTicket:
        self._execute(
            """INSERT INTO approval_tickets
               (ticket_id, run_id, step_id, status, prompt, payload_json, decision,
                reviewer_comment, created_at, resolved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ticket.ticket_id,
                ticket.run_id,
                ticket.step_id,
                ticket.status.value,
                ticket.prompt,
                _json(ticket.payload) if ticket.payload is not None else None,
                ticket.decision,
                ticket.reviewer_comment,
                ticket.created_at.isoformat(),
                ticket.resolved_at.isoformat() if ticket.resolved_at else None,
            ),
        )
        return ticket

    def update_approval_ticket(self, ticket: ApprovalTicket) -> ApprovalTicket:
        self._execute(
            """UPDATE approval_tickets SET status=?, prompt=?, payload_json=?, decision=?,
               reviewer_comment=?, created_at=?, resolved_at=? WHERE ticket_id=?""",
            (
                ticket.status.value,
                ticket.prompt,
                _json(ticket.payload) if ticket.payload is not None else None,
                ticket.decision,
                ticket.reviewer_comment,
                ticket.created_at.isoformat(),
                ticket.resolved_at.isoformat() if ticket.resolved_at else None,
                ticket.ticket_id,
            ),
        )
        return ticket

    def resolve_approval_ticket_atomic(
        self,
        ticket_id: str,
        status: ApprovalStatus,
        decision: str,
        reviewer_comment: str | None = None,
        resolved_at: datetime | None = None,
    ) -> ApprovalTicket:
        """Resolve a pending ticket with a compare-and-update guard."""

        try:
            resolved_status = ApprovalStatus(status)
        except ValueError as exc:
            raise WorkflowValidationError("Invalid approval status") from exc
        if resolved_status == ApprovalStatus.PENDING:
            raise WorkflowValidationError("A pending ticket cannot be resolved")
        timestamp = resolved_at or datetime.now(UTC)
        cursor = self._execute(
            """UPDATE approval_tickets
               SET status=?, decision=?, reviewer_comment=?, resolved_at=?
               WHERE ticket_id=? AND status=?""",
            (
                resolved_status.value,
                decision,
                reviewer_comment,
                timestamp.isoformat(),
                ticket_id,
                ApprovalStatus.PENDING.value,
            ),
        )
        if cursor.rowcount != 1:
            raise WorkflowValidationError(f"Approval ticket '{ticket_id}' is already resolved")
        return self.get_approval_ticket(ticket_id)

    def get_approval_ticket(self, ticket_id: str) -> ApprovalTicket:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT * FROM approval_tickets WHERE ticket_id = ?", (ticket_id,)
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError(f"Approval ticket '{ticket_id}' was not found")
        return self._approval_from_row(row)

    def list_approval_tickets(
        self, run_id: str | None = None, pending_only: bool = False
    ) -> list[ApprovalTicket]:
        with self.db.lock:
            sql = "SELECT * FROM approval_tickets"
            params: tuple[Any, ...] = ()
            if run_id is not None:
                sql += " WHERE run_id = ?"
                params = (run_id,)
            if pending_only:
                sql += " WHERE " if run_id is None else " AND "
                sql += "status = ?"
                params += (ApprovalStatus.PENDING.value,)
            sql += " ORDER BY created_at"
            rows = self.db.connection.execute(sql, params).fetchall()
        return [self._approval_from_row(row) for row in rows]

    @staticmethod
    def _approval_from_row(row: Any) -> ApprovalTicket:
        return ApprovalTicket(
            ticket_id=row["ticket_id"],
            run_id=row["run_id"],
            step_id=row["step_id"],
            status=ApprovalStatus(row["status"]),
            prompt=row["prompt"],
            payload=_load(row["payload_json"]),
            decision=row["decision"],
            reviewer_comment=row["reviewer_comment"],
            created_at=_dt(row["created_at"]),
            resolved_at=_dt(row["resolved_at"]),
        )

    def create_artifact(self, artifact: ArtifactRecord) -> ArtifactRecord:
        self._execute(
            """INSERT INTO artifacts
               (artifact_id, run_id, step_id, name, content_json, mime_type,
                metadata_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                artifact.artifact_id,
                artifact.run_id,
                artifact.step_id,
                artifact.name,
                _json(artifact.content) if artifact.content is not None else None,
                artifact.mime_type,
                _json(artifact.metadata),
                artifact.created_at.isoformat(),
            ),
        )
        return artifact

    def list_artifacts(self, run_id: str, step_id: str | None = None) -> list[ArtifactRecord]:
        with self.db.lock:
            sql = "SELECT * FROM artifacts WHERE run_id = ?"
            params: tuple[Any, ...] = (run_id,)
            if step_id is not None:
                sql += " AND step_id = ?"
                params += (step_id,)
            sql += " ORDER BY created_at"
            rows = self.db.connection.execute(sql, params).fetchall()
        return [self._artifact_from_row(row) for row in rows]

    @staticmethod
    def _artifact_from_row(row: Any) -> ArtifactRecord:
        return ArtifactRecord(
            artifact_id=row["artifact_id"],
            run_id=row["run_id"],
            step_id=row["step_id"],
            name=row["name"],
            content=_load(row["content_json"]),
            mime_type=row["mime_type"],
            metadata=_load(row["metadata_json"], {}),
            created_at=_dt(row["created_at"]),
        )

    def get_artifact(self, artifact_id: str) -> ArtifactRecord:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError(f"Artifact '{artifact_id}' was not found")
        return self._artifact_from_row(row)

    def delete_artifact(self, artifact_id: str) -> None:
        self._execute("DELETE FROM artifacts WHERE artifact_id = ?", (artifact_id,))

    def record_audit(self, event: AuditEvent) -> AuditEvent:
        self._execute(
            """INSERT INTO audit_events
               (event_id, run_id, event_type, step_id, payload_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                event.event_id,
                event.run_id,
                event.event_type,
                event.step_id,
                _json(event.payload),
                event.created_at.isoformat(),
            ),
        )
        return event

    def list_audit_events(self, run_id: str) -> list[AuditEvent]:
        with self.db.lock:
            rows = self.db.connection.execute(
                "SELECT * FROM audit_events WHERE run_id = ? ORDER BY created_at, rowid", (run_id,)
            ).fetchall()
        return [
            AuditEvent(
                event_id=row["event_id"],
                run_id=row["run_id"],
                event_type=row["event_type"],
                step_id=row["step_id"],
                payload=_load(row["payload_json"], {}),
                created_at=_dt(row["created_at"]),
            )
            for row in rows
        ]

    def save_snapshot(self, snapshot: SourceSnapshot) -> SourceSnapshot:
        self._execute(
            """INSERT INTO source_snapshots
               (snapshot_id, source_uri, content_json, content_hash, metadata_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                snapshot.snapshot_id,
                snapshot.source_uri,
                _json(snapshot.content) if snapshot.content is not None else None,
                snapshot.content_hash,
                _json(snapshot.metadata),
                snapshot.created_at.isoformat(),
            ),
        )
        return snapshot

    def get_snapshot(self, snapshot_id: str) -> SourceSnapshot:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT * FROM source_snapshots WHERE snapshot_id = ?", (snapshot_id,)
            ).fetchone()
        if row is None:
            raise ResourceNotFoundError(f"Snapshot '{snapshot_id}' was not found")
        return SourceSnapshot(
            snapshot_id=row["snapshot_id"],
            source_uri=row["source_uri"],
            content=_load(row["content_json"]),
            content_hash=row["content_hash"],
            metadata=_load(row["metadata_json"], {}),
            created_at=_dt(row["created_at"]),
        )

    def get_latest_snapshot(self, source_uri: str) -> SourceSnapshot | None:
        with self.db.lock:
            row = self.db.connection.execute(
                "SELECT snapshot_id FROM source_snapshots WHERE source_uri = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1",
                (source_uri,),
            ).fetchone()
            return self.get_snapshot(row["snapshot_id"]) if row else None

    def list_snapshots(self, source_uri: str | None = None) -> list[SourceSnapshot]:
        with self.db.lock:
            if source_uri is None:
                rows = self.db.connection.execute(
                    "SELECT snapshot_id FROM source_snapshots ORDER BY created_at"
                ).fetchall()
            else:
                rows = self.db.connection.execute(
                    "SELECT snapshot_id FROM source_snapshots "
                    "WHERE source_uri = ? ORDER BY created_at",
                    (source_uri,),
                ).fetchall()
        return [self.get_snapshot(row["snapshot_id"]) for row in rows]

    def delete_snapshot(self, snapshot_id: str) -> None:
        self._execute("DELETE FROM source_snapshots WHERE snapshot_id = ?", (snapshot_id,))

    def run_statistics(self, run_id: str) -> dict[str, Any]:
        with self.db.lock:
            row = self.db.connection.execute(
                """SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = 'succeeded' THEN 1 ELSE 0 END) AS succeeded,
                   SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed,
                   SUM(cost_usd) AS cost_usd FROM step_executions WHERE run_id = ?""",
                (run_id,),
            ).fetchone()
        return {
            "total_steps": row["total"] or 0,
            "succeeded_steps": row["succeeded"] or 0,
            "failed_steps": row["failed"] or 0,
            "cost_usd": row["cost_usd"] or 0.0,
        }

    # Convenient aliases for callers that use repository-oriented names.
    save_run = create_run
    save_step_execution = upsert_step_execution
    get_steps_for_run = list_step_executions
    get_approvals_for_run = list_approval_tickets
    get_artifacts_for_run = list_artifacts
    get_audit_events = list_audit_events
