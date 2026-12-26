"""HTTP models for the workflow editor, run viewer and approval inbox."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from sopforge.domain.models import (
    ApprovalTicket,
    AuditEvent,
    InputFieldSpec,
    RunStatus,
    StepExecution,
    WorkflowSpec,
)
from sopforge.engine import build_dag_plan


class DAGPlanDTO(BaseModel):
    topological_order: list[str]
    layers: list[list[str]]
    edges: dict[str, list[str]]

    @classmethod
    def for_workflow(cls, workflow: WorkflowSpec) -> "DAGPlanDTO":
        return cls.model_validate(build_dag_plan(workflow), from_attributes=True)


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    llm_provider: str
    workflow_count: int
    pending_approvals: int


class BlueprintSummary(BaseModel):
    id: str
    name: str
    version: str
    category: str | None
    description: str | None
    monetization_model: str | None
    estimated_manual_minutes: int | None
    budget_usd: float | None
    inputs_schema: dict[str, InputFieldSpec]
    tags: list[str]
    step_count: int
    is_builtin: bool
    dag: DAGPlanDTO
    sample_inputs: dict[str, Any]


class BlueprintDetail(BlueprintSummary):
    spec: WorkflowSpec
    raw_yaml: str


class ValidateYamlRequest(BaseModel):
    yaml_content: str


class ValidateYamlResponse(BaseModel):
    valid: bool
    workflow: WorkflowSpec | None = None
    dag: DAGPlanDTO | None = None
    error: str | None = None


class CreateBlueprintRequest(BaseModel):
    yaml_content: str


class StartRunRequest(BaseModel):
    workflow_id: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    use_sample: bool = False


class StepCountSummary(BaseModel):
    total: int
    pending: int
    running: int
    waiting_approval: int
    succeeded: int
    failed: int
    skipped: int
    cancelled: int


class RunSummary(BaseModel):
    run_id: str
    workflow_id: str
    workflow_name: str
    workflow_category: str | None
    estimated_manual_minutes: int | None
    status: RunStatus
    total_cost_usd: float
    total_tokens: int
    budget_usd: float
    step_counts: StepCountSummary
    pending_approvals_count: int
    artifact_count: int
    error: str | None
    reviewer_comment: str | None
    created_at: datetime
    updated_at: datetime


class ArtifactMeta(BaseModel):
    artifact_id: str
    run_id: str
    step_id: str
    name: str
    mime_type: str
    metadata: dict[str, Any]
    created_at: datetime


class ArtifactDetail(ArtifactMeta):
    content: Any


class ApprovalInboxItem(ApprovalTicket):
    workflow_id: str
    workflow_name: str
    step_name: str
    allow_edit: bool
    checklist: list[str]


class RunDetailResponse(BaseModel):
    run: RunSummary
    inputs: dict[str, Any]
    workflow: WorkflowSpec
    dag: DAGPlanDTO
    steps: list[StepExecution]
    approvals: list[ApprovalInboxItem]
    artifacts: list[ArtifactMeta]
    events: list[AuditEvent]


class ResolveApprovalRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = ""
    edited_payload: Any = None
    auto_resume: bool = True


class ResumeRunRequest(BaseModel):
    extra_context: dict[str, Any] | None = None


class _RunMetrics(BaseModel):
    total_runs: int
    succeeded_runs: int
    failed_runs: int
    waiting_approval_runs: int
    running_runs: int
    cancelled_runs: int
    success_rate: float = Field(description="Succeeded runs divided by all runs, from 0 to 1")
    pending_approvals: int
    total_cost_usd: float
    total_tokens: int
    estimated_hours_saved: float = Field(description="Manual hours for successful runs only")


class WorkflowMetrics(_RunMetrics):
    workflow_id: str
    workflow_name: str
    workflow_category: str | None


class DailyMetric(_RunMetrics):
    date: date


class AnalyticsOverviewResponse(_RunMetrics):
    by_workflow: list[WorkflowMetrics]
    daily_trend: list[DailyMetric]
