"""Blueprint catalog and editor endpoints."""

import json
import sqlite3

import yaml
from fastapi import APIRouter, HTTPException, Response

from sopforge.api.deps import Services
from sopforge.api.schemas import (
    BlueprintDetail,
    BlueprintSummary,
    CreateBlueprintRequest,
    DAGPlanDTO,
    ValidateYamlRequest,
    ValidateYamlResponse,
)
from sopforge.blueprints import get_builtin_blueprint_yaml, get_sample_inputs
from sopforge.domain.errors import WorkflowValidationError
from sopforge.domain.models import WorkflowSpec
from sopforge.engine import parse_workflow_yaml

router = APIRouter(prefix="/blueprints", tags=["blueprints"])


def _parse(source: str) -> WorkflowSpec:
    try:
        workflow = parse_workflow_yaml(source)
        # YAML can contain recursive structures and non-finite floats that cannot
        # round-trip through the API and SQLite JSON storage.
        json.dumps(workflow.model_dump(mode="json"), allow_nan=False)
    except (ValueError, TypeError, RecursionError, OverflowError) as exc:
        raise WorkflowValidationError(f"Invalid workflow YAML: {exc}") from exc
    return workflow


def _summary(workflow: WorkflowSpec, builtin: bool) -> BlueprintSummary:
    return BlueprintSummary(
        **workflow.model_dump(exclude={"steps"}),
        step_count=len(workflow.steps),
        is_builtin=builtin,
        dag=DAGPlanDTO.for_workflow(workflow),
        sample_inputs=get_sample_inputs(workflow.id) if builtin else {},
    )


def _detail(workflow: WorkflowSpec, builtin: bool) -> BlueprintDetail:
    summary = _summary(workflow, builtin)
    raw_yaml = (
        get_builtin_blueprint_yaml(workflow.id)
        if builtin
        else yaml.safe_dump(
            workflow.model_dump(mode="json", exclude_defaults=True),
            allow_unicode=True,
            sort_keys=False,
        )
    )
    return BlueprintDetail(**summary.model_dump(), spec=workflow, raw_yaml=raw_yaml)


@router.get("")
def list_blueprints(services: Services) -> list[BlueprintSummary]:
    workflows = services.storage.list_workflows()
    workflows.sort(key=lambda w: (w.id not in services.builtin_ids, w.id))
    return [_summary(w, w.id in services.builtin_ids) for w in workflows]


@router.get("/{workflow_id}")
def get_blueprint(workflow_id: str, services: Services) -> BlueprintDetail:
    return _detail(services.storage.get_workflow(workflow_id), workflow_id in services.builtin_ids)


@router.post("/validate")
def validate_yaml(request: ValidateYamlRequest) -> ValidateYamlResponse:
    try:
        workflow = _parse(request.yaml_content)
        dag = DAGPlanDTO.for_workflow(workflow)
    except WorkflowValidationError as exc:
        return ValidateYamlResponse(valid=False, error=str(exc))
    return ValidateYamlResponse(valid=True, workflow=workflow, dag=dag)


@router.post("", status_code=201)
def save_blueprint(request: CreateBlueprintRequest, services: Services) -> BlueprintDetail:
    workflow = _parse(request.yaml_content)
    if workflow.id in services.builtin_ids:
        raise HTTPException(409, "Built-in blueprints cannot be overwritten")
    detail = _detail(workflow, False)  # Validate the DAG before persisting anything.
    services.storage.save_workflow(workflow)
    return detail


@router.delete("/{workflow_id}", status_code=204)
def delete_blueprint(workflow_id: str, services: Services) -> Response:
    if workflow_id in services.builtin_ids:
        raise HTTPException(400, "Built-in blueprints cannot be deleted")
    try:
        with services.storage.transaction():
            services.storage.get_workflow(workflow_id)
            services.storage.delete_workflow(workflow_id)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "This blueprint is referenced by existing runs") from exc
    return Response(status_code=204)
