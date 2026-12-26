"""Abstractions for workflow step execution."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field, field_validator

from sopforge.domain.models import StepSpec, WorkflowSpec


class ArtifactDraft(BaseModel):
    name: str
    content: Any
    mime_type: str = "text/plain"
    metadata: dict[str, Any] = Field(default_factory=dict)


class StepResult(BaseModel):
    output: Any = None
    tokens_used: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    artifacts: list[ArtifactDraft] = Field(default_factory=list)
    pause_for_approval: bool = False
    approval_prompt: str | None = None
    approval_payload: Any = None

    @field_validator("cost_usd")
    @classmethod
    def validate_cost(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("cost_usd must be finite")
        return value


class ExecutionContext(BaseModel):
    run_id: str
    workflow: WorkflowSpec
    step: StepSpec
    resolved_config: dict[str, Any] = Field(default_factory=dict)
    inputs: dict[str, Any] = Field(default_factory=dict)
    steps: dict[str, Any] = Field(default_factory=dict)
    meta: dict[str, Any] = Field(default_factory=dict)
    attempt: int = 1


class StepExecutor(ABC):
    """Implement one workflow step type."""

    @abstractmethod
    async def execute(self, context: ExecutionContext) -> StepResult:
        """Execute a step with the fully rendered context."""
        raise NotImplementedError
