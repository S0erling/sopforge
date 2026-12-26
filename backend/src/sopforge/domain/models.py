"""Pydantic v2 models used throughout the SOPForge domain."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(UTC)


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RetryPolicy(BaseModel):
    max_attempts: int = Field(default=1, ge=1)
    backoff_seconds: float = Field(default=0.0, ge=0)
    backoff_multiplier: float = Field(default=1.0, ge=0)


class InputFieldSpec(BaseModel):
    name: str | None = None
    type: str = "string"
    required: bool = True
    default: Any = None
    description: str | None = None


class StepSpec(BaseModel):
    id: str = Field(min_length=1)
    name: str
    type: str = Field(min_length=1)
    depends_on: list[str] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    timeout_seconds: float | None = Field(default=None, gt=0)
    idempotent: bool = True
    condition: str | bool | None = None
    description: str | None = None


class WorkflowSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    name: str
    version: str = "1.0.0"
    category: str | None = None
    monetization_model: str | None = None
    estimated_manual_minutes: int | None = Field(default=None, ge=0)
    description: str | None = None
    budget_usd: float | None = Field(default=None, ge=0)
    inputs_schema: dict[str, InputFieldSpec] = Field(default_factory=dict)
    steps: list[StepSpec] = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_input_schema(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        schema = value.get("inputs_schema", {})
        if isinstance(schema, list):
            normalized: dict[str, Any] = {}
            for field in schema:
                if isinstance(field, dict) and field.get("name"):
                    normalized[field["name"]] = field
            value = {**value, "inputs_schema": normalized}
        elif isinstance(schema, dict):
            normalized = {}
            for name, field in schema.items():
                if isinstance(field, str):
                    field = {"type": field}
                elif field is None:
                    field = {}
                elif not isinstance(field, dict):
                    field = {"default": field}
                normalized[name] = {"name": name, **field}
            value = {**value, "inputs_schema": normalized}
        return value


class QualityCheckResult(BaseModel):
    rule: str
    passed: bool
    message: str
    actual: Any = None
    expected: Any = None


class QualityResult(BaseModel):
    passed: bool
    score: float = Field(default=0.0, ge=0, le=1)
    checks: list[QualityCheckResult] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)


class RunRecord(BaseModel):
    run_id: str = Field(default_factory=lambda: str(uuid4()))
    workflow_id: str
    workflow_snapshot: WorkflowSpec | None = None
    status: RunStatus = RunStatus.PENDING
    inputs: dict[str, Any] = Field(default_factory=dict)
    budget_usd: float = Field(default=5.0, ge=0)
    total_cost_usd: float = Field(default=0.0, ge=0)
    context: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    reviewer_comment: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class StepExecution(BaseModel):
    run_id: str
    step_id: str
    status: StepStatus = StepStatus.PENDING
    attempt: int = 0
    idempotency_key: str | None = None
    resolved_config: dict[str, Any] = Field(default_factory=dict)
    input: dict[str, Any] = Field(default_factory=dict)
    output: Any = None
    error: str | None = None
    tokens_used: int = 0
    cost_usd: float = Field(default=0.0, ge=0)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    reviewer_comment: str | None = None


class ApprovalTicket(BaseModel):
    ticket_id: str = Field(default_factory=lambda: str(uuid4()))
    run_id: str
    step_id: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    prompt: str
    payload: Any = None
    decision: str | None = None
    reviewer_comment: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    resolved_at: datetime | None = None


class ArtifactRecord(BaseModel):
    artifact_id: str = Field(default_factory=lambda: str(uuid4()))
    run_id: str
    step_id: str
    name: str
    content: Any
    mime_type: str = "text/plain"
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class AuditEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    run_id: str
    event_type: str
    step_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class SourceSnapshot(BaseModel):
    snapshot_id: str = Field(default_factory=lambda: str(uuid4()))
    source_uri: str
    content: Any
    content_hash: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
