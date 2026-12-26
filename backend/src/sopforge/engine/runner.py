"""Async workflow runner coordinating DAG execution and persistence."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sopforge.config import Settings
from sopforge.domain.errors import (
    BudgetExceededError,
    InvalidStateTransitionError,
    ResourceNotFoundError,
    TemplateRenderError,
    WorkflowValidationError,
)
from sopforge.domain.models import (
    ApprovalStatus,
    ApprovalTicket,
    ArtifactRecord,
    AuditEvent,
    RunRecord,
    RunStatus,
    StepExecution,
    StepSpec,
    StepStatus,
    WorkflowSpec,
)
from sopforge.domain.state_machine import assert_run_transition, assert_step_transition
from sopforge.executors.approval import HumanApprovalExecutor
from sopforge.executors.base import ExecutionContext, StepResult
from sopforge.executors.registry import ExecutorRegistry
from sopforge.storage.repositories import Storage

from .dag import DAGPlan, build_dag_plan
from .parser import evaluate_condition, render_template_value, validate_inputs


def _utc_now() -> datetime:
    return datetime.now(UTC)


class _StepOutputView(dict[str, Any]):
    """Expose a step result through both direct keys and an ``output`` attribute."""

    def __init__(self, output: Any) -> None:
        super().__init__(output if isinstance(output, dict) else {})
        self._output = output

    @property
    def output(self) -> Any:
        return self._output

    def __getitem__(self, key: str) -> Any:
        if key == "output":
            return self._output
        return super().__getitem__(key)


@dataclass
class _StepOutcome:
    step_id: str
    status: StepStatus
    output: Any = None
    cost_usd: float = 0.0
    tokens_used: int = 0
    error: str | None = None
    paused_ticket_id: str | None = None
    reused: bool = False


class WorkflowRunner:
    def __init__(
        self,
        storage: Storage,
        registry: ExecutorRegistry,
        settings: Settings | None = None,
    ) -> None:
        self.storage = storage
        self.registry = registry
        self.settings = settings or Settings()
        self._run_locks: dict[str, asyncio.Lock] = {}

    def _lock_for(self, run_id: str) -> asyncio.Lock:
        return self._run_locks.setdefault(run_id, asyncio.Lock())

    async def start_run(
        self, workflow: WorkflowSpec, inputs: dict[str, Any] | None = None
    ) -> RunRecord:
        validated_inputs = validate_inputs(workflow, inputs)
        plan = build_dag_plan(workflow)
        self.storage.save_workflow(workflow)
        run = RunRecord(
            workflow_id=workflow.id,
            workflow_snapshot=workflow,
            inputs=validated_inputs,
            budget_usd=workflow.budget_usd
            if workflow.budget_usd is not None
            else self.settings.default_budget_usd,
            context={"meta": {"workflow_version": workflow.version}},
        )
        self.storage.create_run(run)
        self._audit(run.run_id, "run_created", payload={"workflow_id": workflow.id})
        async with self._lock_for(run.run_id):
            run = self._transition_run(run, RunStatus.RUNNING)
            self._audit(run.run_id, "run_started")
            return await self._execute_plan(run, workflow, plan)

    async def resume_run(
        self,
        run_id: str,
        workflow: WorkflowSpec,
        extra_context: dict[str, Any] | None = None,
    ) -> RunRecord:
        initial = self.storage.get_run(run_id)
        if initial.workflow_id != workflow.id:
            raise WorkflowValidationError(
                f"Run '{run_id}' belongs to workflow '{initial.workflow_id}', not '{workflow.id}'"
            )
        async with self._lock_for(run_id):
            run = self.storage.get_run(run_id)
            workflow = self.storage.get_run_workflow(run_id)
            if run.status in {
                RunStatus.SUCCEEDED,
                RunStatus.CANCELLED,
                RunStatus.WAITING_APPROVAL,
            }:
                return run
            if run.status == RunStatus.RUNNING:
                manual_resume = run.context.get("meta", {}).get("_manual_resume_required", False)
                if not manual_resume:
                    raise InvalidStateTransitionError("run", RunStatus.RUNNING.value, "running")
                context = dict(run.context)
                meta = dict(context.get("meta", {}))
                meta.pop("_manual_resume_required", None)
                context["meta"] = meta
                run.context = context
                run.updated_at = _utc_now()
                self.storage.update_run(run)
            elif not self.storage.claim_run_execution(
                run_id, (RunStatus.PENDING, RunStatus.FAILED)
            ):
                current = self.storage.get_run(run_id)
                if current.status in {
                    RunStatus.SUCCEEDED,
                    RunStatus.CANCELLED,
                    RunStatus.WAITING_APPROVAL,
                }:
                    return current
                raise InvalidStateTransitionError("run", current.status.value, "running")
            run = self.storage.get_run(run_id)
            plan = build_dag_plan(workflow)
            if extra_context:
                context = dict(run.context)
                meta = dict(context.get("meta", {}))
                meta.update(extra_context)
                context["meta"] = meta
                run.context = context
                run.updated_at = _utc_now()
                self.storage.update_run(run)
            self._audit(run.run_id, "run_resumed", payload={"extra_context": extra_context or {}})
            return await self._execute_plan(run, workflow, plan)

    async def resolve_approval(
        self,
        ticket_id: str,
        workflow: WorkflowSpec,
        decision: str,
        comment: str = "",
        edited_payload: Any = None,
        auto_resume: bool = True,
    ) -> RunRecord:
        ticket = self.storage.get_approval_ticket(ticket_id)
        async with self._lock_for(ticket.run_id):
            return await self._resolve_approval_locked(
                ticket_id, workflow, decision, comment, edited_payload, auto_resume
            )

    async def _resolve_approval_locked(
        self,
        ticket_id: str,
        workflow: WorkflowSpec,
        decision: str,
        comment: str = "",
        edited_payload: Any = None,
        auto_resume: bool = True,
    ) -> RunRecord:
        normalized = decision.lower().strip()
        if normalized not in {ApprovalStatus.APPROVED.value, ApprovalStatus.REJECTED.value}:
            raise WorkflowValidationError("Approval decision must be 'approved' or 'rejected'")

        with self.storage.transaction():
            ticket = self.storage.get_approval_ticket(ticket_id)
            run = self.storage.get_run(ticket.run_id)
            if run.workflow_id != workflow.id:
                raise WorkflowValidationError("Approval workflow does not match the run workflow")
            workflow = self.storage.get_run_workflow(run.run_id)
            step = self.storage.get_step_execution(ticket.run_id, ticket.step_id)
            if step is None:
                raise ResourceNotFoundError(f"Step execution '{ticket.step_id}' was not found")
            if (
                normalized == ApprovalStatus.APPROVED.value
                and edited_payload is not None
                and not HumanApprovalExecutor.allows_edit(step.resolved_config)
            ):
                raise WorkflowValidationError("本次审批不允许编辑。")

            resolved_status = (
                ApprovalStatus.APPROVED
                if normalized == ApprovalStatus.APPROVED.value
                else ApprovalStatus.REJECTED
            )
            ticket = self.storage.resolve_approval_ticket_atomic(
                ticket_id,
                status=resolved_status,
                decision=normalized,
                reviewer_comment=comment or None,
                resolved_at=_utc_now(),
            )

            if normalized == ApprovalStatus.APPROVED.value:
                payload = ticket.payload if edited_payload is None else edited_payload
                assert_step_transition(step.status, StepStatus.SUCCEEDED)
                step.status = StepStatus.SUCCEEDED
                step.output = payload
                step.error = None
                step.finished_at = _utc_now()
                step.reviewer_comment = comment or None
                self.storage.upsert_step_execution(step)
                if run.status == RunStatus.WAITING_APPROVAL:
                    run = self._transition_run(run, RunStatus.RUNNING)
                run.reviewer_comment = comment or None
                if not auto_resume:
                    context = dict(run.context)
                    meta = dict(context.get("meta", {}))
                    meta["_manual_resume_required"] = True
                    context["meta"] = meta
                    run.context = context
                run.updated_at = _utc_now()
                self.storage.update_run(run)
                self._audit(
                    run.run_id,
                    "approval_resolved",
                    step_id=step.step_id,
                    payload={"ticket_id": ticket_id, "decision": normalized, "comment": comment},
                )
            else:
                assert_step_transition(step.status, StepStatus.FAILED)
                step.status = StepStatus.FAILED
                step.error = comment or "Approval rejected"
                step.reviewer_comment = comment or None
                step.finished_at = _utc_now()
                self.storage.upsert_step_execution(step)
                if run.status != RunStatus.FAILED:
                    run = self._transition_run(run, RunStatus.FAILED)
                run.error = step.error
                run.reviewer_comment = comment or None
                run.updated_at = _utc_now()
                self.storage.update_run(run)
                approval_layer = next(
                    (
                        layer
                        for layer in build_dag_plan(workflow).layers
                        if step.step_id in layer
                    ),
                    [],
                )
                if approval_layer:
                    self._close_wave_approvals(run.run_id, approval_layer, step.error)
                self._audit(
                    run.run_id,
                    "approval_rejected",
                    step_id=step.step_id,
                    payload={"ticket_id": ticket_id, "comment": comment},
                )

        if normalized == ApprovalStatus.APPROVED.value and auto_resume:
            plan = build_dag_plan(workflow)
            return await self._execute_plan(run, workflow, plan)
        return run

    async def cancel_run(self, run_id: str) -> RunRecord:
        # In-flight executors hold the run lock and may be waiting for cancellation.
        with self.storage.transaction():
            run = self.storage.get_run(run_id)
            if run.status not in {
                RunStatus.PENDING,
                RunStatus.RUNNING,
                RunStatus.WAITING_APPROVAL,
            }:
                return run

            run = self._transition_run(run, RunStatus.CANCELLED)
            run.error = "Run cancelled"
            run.updated_at = _utc_now()
            self.storage.update_run(run)

            for ticket in self.storage.list_approval_tickets(run_id, pending_only=True):
                ticket.status = ApprovalStatus.REJECTED
                ticket.decision = "cancelled"
                ticket.reviewer_comment = "Run cancelled"
                ticket.resolved_at = _utc_now()
                self.storage.update_approval_ticket(ticket)
                self._audit(
                    run_id,
                    "approval_cancelled",
                    step_id=ticket.step_id,
                    payload={"ticket_id": ticket.ticket_id},
                )

            workflow = self.storage.get_run_workflow(run.run_id)
            executions = {
                execution.step_id: execution
                for execution in self.storage.list_step_executions(run_id)
            }
            for spec in workflow.steps:
                execution = executions.get(spec.id)
                if execution is None:
                    execution = StepExecution(
                        run_id=run_id,
                        step_id=spec.id,
                        status=StepStatus.PENDING,
                        resolved_config=spec.config,
                        input=run.inputs,
                    )
                if execution.status in {
                    StepStatus.PENDING,
                    StepStatus.RUNNING,
                    StepStatus.WAITING_APPROVAL,
                }:
                    assert_step_transition(execution.status, StepStatus.CANCELLED)
                    execution.status = StepStatus.CANCELLED
                    execution.output = None
                    execution.error = "Run cancelled"
                    execution.finished_at = _utc_now()
                    self.storage.upsert_step_execution(execution)

            self._audit(run_id, "run_cancelled")
            return run

    async def _execute_plan(
        self, run: RunRecord, workflow: WorkflowSpec, plan: DAGPlan
    ) -> RunRecord:
        step_outputs = {
            execution.step_id: execution.output
            for execution in self.storage.list_step_executions(run.run_id)
            if execution.status in {StepStatus.SUCCEEDED, StepStatus.SKIPPED}
        }
        meta = dict(run.context.get("meta", {}))
        step_by_id = {step.id: step for step in workflow.steps}
        for layer in plan.layers:
            current = self.storage.get_run(run.run_id)
            if current.status != RunStatus.RUNNING:
                return current
            run = current
            context = {
                "inputs": run.inputs,
                "steps": {
                    step_id: _StepOutputView(output) for step_id, output in step_outputs.items()
                },
                "meta": meta,
            }
            gathered = await asyncio.gather(
                *(self._execute_step(run, step_by_id[step_id], context) for step_id in layer),
                return_exceptions=True,
            )
            outcomes: list[_StepOutcome] = []
            for step_id, result in zip(layer, gathered, strict=True):
                if isinstance(result, Exception):
                    outcomes.append(
                        self._persist_unexpected_failure(
                            run, step_by_id[step_id], context, result
                        )
                    )
                else:
                    outcomes.append(result)

            current = self.storage.get_run(run.run_id)
            if current.status != RunStatus.RUNNING:
                return current
            run = current
            wave_cost = sum(outcome.cost_usd for outcome in outcomes)
            if not math.isfinite(wave_cost) or wave_cost < 0:
                raise WorkflowValidationError("Wave cost must be a finite non-negative number")
            run.total_cost_usd += wave_cost
            for outcome in sorted(outcomes, key=lambda item: item.step_id):
                if outcome.status in {StepStatus.SUCCEEDED, StepStatus.SKIPPED}:
                    step_outputs[outcome.step_id] = outcome.output

            failed = sorted(
                (outcome for outcome in outcomes if outcome.status == StepStatus.FAILED),
                key=lambda item: item.step_id,
            )
            budget_exceeded = run.total_cost_usd > run.budget_usd
            if failed or budget_exceeded:
                error = (
                    failed[0].error or f"Step '{failed[0].step_id}' failed"
                    if failed
                    else str(
                        BudgetExceededError(
                            f"Run cost {run.total_cost_usd:.6f} exceeded "
                            f"budget {run.budget_usd:.6f}"
                        )
                    )
                )
                self._close_wave_approvals(run.run_id, layer, error)
                run.error = error
                run.context = {"meta": meta, "steps": step_outputs}
                run = self._transition_run(run, RunStatus.FAILED)
                if budget_exceeded:
                    self._audit(
                        run.run_id,
                        "budget_exceeded",
                        payload={"total_cost_usd": run.total_cost_usd},
                    )
                return run

            run.context = {"meta": meta, "steps": step_outputs}
            if any(outcome.status == StepStatus.WAITING_APPROVAL for outcome in outcomes):
                run = self._transition_run(run, RunStatus.WAITING_APPROVAL)
                return run
            self.storage.update_run(run)

        run = self.storage.get_run(run.run_id)
        if run.status == RunStatus.RUNNING:
            run.context = {"meta": meta, "steps": step_outputs}
            run = self._transition_run(run, RunStatus.SUCCEEDED)
            self._audit(run.run_id, "run_succeeded", payload={"total_cost_usd": run.total_cost_usd})
        return run

    async def _execute_step(
        self,
        run: RunRecord,
        step: StepSpec,
        context: dict[str, Any],
    ) -> _StepOutcome:
        if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
            return _StepOutcome(step.id, StepStatus.CANCELLED)

        existing = self.storage.get_step_execution(run.run_id, step.id)
        if existing and existing.status == StepStatus.WAITING_APPROVAL:
            pending = self.storage.list_approval_tickets(run.run_id, pending_only=True)
            if any(ticket.step_id == step.id for ticket in pending):
                return _StepOutcome(
                    step.id,
                    StepStatus.WAITING_APPROVAL,
                    output=existing.output,
                    reused=True,
                )

        try:
            should_run = evaluate_condition(step.condition, context)
        except TemplateRenderError as exc:
            return self._persist_step_failure(
                run, step, context, f"{type(exc).__name__}: {exc}"
            )
        if not should_run:
            execution = StepExecution(
                run_id=run.run_id,
                step_id=step.id,
                status=StepStatus.SKIPPED,
                attempt=0,
                resolved_config=step.config,
                input=context.get("inputs", {}),
                finished_at=_utc_now(),
            )
            with self.storage.transaction():
                if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                    return _StepOutcome(step.id, StepStatus.CANCELLED)
                self.storage.upsert_step_execution(execution)
                self._audit(run.run_id, "step_skipped", step_id=step.id)
            return _StepOutcome(step.id, StepStatus.SKIPPED)

        try:
            resolved_config = render_template_value(step.config, context)
        except TemplateRenderError as exc:
            return self._persist_step_failure(
                run, step, context, f"{type(exc).__name__}: {exc}"
            )
        resolved_step = step.model_copy(update={"config": resolved_config})
        idempotency_key = hashlib.sha256(
            json.dumps(
                {"run_id": run.run_id, "step_id": step.id, "config": resolved_config},
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            ).encode("utf-8")
        ).hexdigest()
        existing = self.storage.get_step_execution(run.run_id, step.id)
        if (
            step.idempotent
            and existing is not None
            and existing.status == StepStatus.SUCCEEDED
            and existing.idempotency_key == idempotency_key
        ):
            self._audit(
                run.run_id,
                "step_reused",
                step_id=step.id,
                payload={"idempotency_key": idempotency_key},
            )
            return _StepOutcome(step.id, StepStatus.SUCCEEDED, output=existing.output, reused=True)

        if run.total_cost_usd >= run.budget_usd and run.total_cost_usd > 0:
            message = str(
                BudgetExceededError(
                    f"Run budget {run.budget_usd:.6f} was exhausted before step '{step.id}'"
                )
            )
            return self._persist_step_failure(
                run,
                resolved_step,
                context,
                message,
                idempotency_key=idempotency_key,
                resolved_config=resolved_config,
            )

        executor = self.registry.get(step.type)
        max_attempts = step.retry.max_attempts
        previous_attempt = existing.attempt if existing else 0
        last_error: str | None = None
        for offset in range(max_attempts):
            if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                return _StepOutcome(step.id, StepStatus.CANCELLED)
            attempt = previous_attempt + offset + 1
            started = _utc_now()
            execution = StepExecution(
                run_id=run.run_id,
                step_id=step.id,
                status=StepStatus.RUNNING,
                attempt=attempt,
                idempotency_key=idempotency_key,
                resolved_config=resolved_config,
                input=context.get("inputs", {}),
                started_at=started,
            )
            self.storage.upsert_step_execution(execution)
            self._audit(run.run_id, "step_started", step_id=step.id, payload={"attempt": attempt})
            if offset:
                delay = step.retry.backoff_seconds * (step.retry.backoff_multiplier ** (offset - 1))
                if delay:
                    await asyncio.sleep(delay)
            try:
                execution_context = ExecutionContext(
                    run_id=run.run_id,
                    workflow=self.storage.get_run_workflow(run.run_id),
                    step=resolved_step,
                    resolved_config=resolved_config,
                    inputs=context.get("inputs", {}),
                    steps=context.get("steps", {}),
                    meta=context.get("meta", {}),
                    attempt=attempt,
                )
                result = await self._call_executor(
                    executor, execution_context, step.timeout_seconds
                )
                if not isinstance(result, StepResult):
                    result = StepResult.model_validate(result)
                self._validate_result_metrics(result)
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}".rstrip(": ")
                if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                    return _StepOutcome(step.id, StepStatus.CANCELLED)
                execution.status = (
                    StepStatus.FAILED if offset == max_attempts - 1 else StepStatus.RUNNING
                )
                execution.error = last_error
                execution.finished_at = _utc_now() if offset == max_attempts - 1 else None
                self.storage.upsert_step_execution(execution)
                self._audit(
                    run.run_id,
                    "step_attempt_failed",
                    step_id=step.id,
                    payload={"attempt": attempt, "error": last_error},
                )
                if offset == max_attempts - 1:
                    self._audit(
                        run.run_id, "step_failed", step_id=step.id, payload={"error": last_error}
                    )
                    return _StepOutcome(step.id, StepStatus.FAILED, error=last_error)
                continue

            current = self.storage.get_run(run.run_id)
            if current.status != RunStatus.RUNNING:
                return _StepOutcome(step.id, StepStatus.CANCELLED)
            projected_cost = current.total_cost_usd + result.cost_usd
            if projected_cost > current.budget_usd:
                message = str(
                    BudgetExceededError(
                        f"Run cost {projected_cost:.6f} exceeded budget "
                        f"{current.budget_usd:.6f}"
                    )
                )
                execution.status = StepStatus.FAILED
                execution.tokens_used = result.tokens_used
                execution.cost_usd = result.cost_usd
                execution.output = None
                execution.error = message
                execution.finished_at = _utc_now()
                self.storage.upsert_step_execution(execution)
                self._audit(run.run_id, "step_failed", step_id=step.id, payload={"error": message})
                return _StepOutcome(
                    step.id,
                    StepStatus.FAILED,
                    cost_usd=result.cost_usd,
                    tokens_used=result.tokens_used,
                    error=message,
                )

            execution.tokens_used = result.tokens_used
            execution.cost_usd = result.cost_usd
            execution.output = result.output
            execution.finished_at = _utc_now()
            if result.pause_for_approval:
                with self.storage.transaction():
                    if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                        return _StepOutcome(step.id, StepStatus.CANCELLED)
                    execution.status = StepStatus.WAITING_APPROVAL
                    self.storage.upsert_step_execution(execution)
                    ticket = ApprovalTicket(
                        run_id=run.run_id,
                        step_id=step.id,
                        prompt=result.approval_prompt or f"Approve output of step '{step.name}'",
                        payload=result.approval_payload
                        if result.approval_payload is not None
                        else result.output,
                    )
                    self.storage.create_approval_ticket(ticket)
                    self._audit(
                        run.run_id,
                        "approval_requested",
                        step_id=step.id,
                        payload={"ticket_id": ticket.ticket_id},
                    )
                return _StepOutcome(
                    step.id,
                    StepStatus.WAITING_APPROVAL,
                    output=execution.output,
                    cost_usd=result.cost_usd,
                    tokens_used=result.tokens_used,
                    paused_ticket_id=ticket.ticket_id,
                )

            with self.storage.transaction():
                if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                    return _StepOutcome(step.id, StepStatus.CANCELLED)
                execution.status = StepStatus.SUCCEEDED
                self.storage.upsert_step_execution(execution)
                for artifact in result.artifacts:
                    self.storage.create_artifact(
                        ArtifactRecord(
                            run_id=run.run_id,
                            step_id=step.id,
                            name=artifact.name,
                            content=artifact.content,
                            mime_type=artifact.mime_type,
                            metadata=artifact.metadata,
                        )
                    )
                self._audit(
                    run.run_id,
                    "step_succeeded",
                    step_id=step.id,
                    payload={"attempt": attempt, "cost_usd": result.cost_usd},
                )
            return _StepOutcome(
                step.id,
                StepStatus.SUCCEEDED,
                output=result.output,
                cost_usd=result.cost_usd,
                tokens_used=result.tokens_used,
            )
        return _StepOutcome(step.id, StepStatus.FAILED, error=last_error or "Step failed")

    def _persist_step_failure(
        self,
        run: RunRecord,
        step: StepSpec,
        context: dict[str, Any],
        error: str,
        *,
        idempotency_key: str | None = None,
        resolved_config: dict[str, Any] | None = None,
    ) -> _StepOutcome:
        if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
            return _StepOutcome(step.id, StepStatus.CANCELLED)
        execution = StepExecution(
            run_id=run.run_id,
            step_id=step.id,
            status=StepStatus.FAILED,
            idempotency_key=idempotency_key,
            resolved_config=resolved_config if resolved_config is not None else step.config,
            input=context.get("inputs", {}),
            error=error,
            finished_at=_utc_now(),
        )
        with self.storage.transaction():
            if self.storage.get_run(run.run_id).status != RunStatus.RUNNING:
                return _StepOutcome(step.id, StepStatus.CANCELLED)
            self.storage.upsert_step_execution(execution)
            self._audit(run.run_id, "step_failed", step_id=step.id, payload={"error": error})
        return _StepOutcome(step.id, StepStatus.FAILED, error=error)

    def _persist_unexpected_failure(
        self,
        run: RunRecord,
        step: StepSpec,
        context: dict[str, Any],
        exception: Exception,
    ) -> _StepOutcome:
        error = f"{type(exception).__name__}: {exception}".rstrip(": ")
        return self._persist_step_failure(run, step, context, error)

    def _close_wave_approvals(self, run_id: str, layer: list[str], reason: str) -> None:
        layer_ids = set(layer)
        with self.storage.transaction():
            for ticket in self.storage.list_approval_tickets(run_id, pending_only=True):
                if ticket.step_id not in layer_ids:
                    continue
                ticket.status = ApprovalStatus.REJECTED
                ticket.decision = "wave_failed"
                ticket.reviewer_comment = reason
                ticket.resolved_at = _utc_now()
                self.storage.update_approval_ticket(ticket)
                execution = self.storage.get_step_execution(run_id, ticket.step_id)
                if execution and execution.status == StepStatus.WAITING_APPROVAL:
                    assert_step_transition(execution.status, StepStatus.FAILED)
                    execution.status = StepStatus.FAILED
                    execution.output = None
                    execution.error = reason
                    execution.finished_at = _utc_now()
                    self.storage.upsert_step_execution(execution)
                self._audit(
                    run_id,
                    "approval_closed",
                    step_id=ticket.step_id,
                    payload={"ticket_id": ticket.ticket_id, "reason": reason},
                )

    @staticmethod
    def _validate_result_metrics(result: StepResult) -> None:
        if result.tokens_used < 0:
            raise WorkflowValidationError("tokens_used must be non-negative")
        if result.cost_usd < 0 or not math.isfinite(result.cost_usd):
            raise WorkflowValidationError("cost_usd must be finite and non-negative")

    @staticmethod
    async def _call_executor(
        executor: Any, context: ExecutionContext, timeout: float | None
    ) -> StepResult:
        call = executor.execute(context)
        if timeout is not None:
            return await asyncio.wait_for(call, timeout=timeout)
        return await call

    def _transition_run(self, run: RunRecord, target: RunStatus) -> RunRecord:
        if run.status != target:
            assert_run_transition(run.status, target)
            run.status = target
        run.updated_at = _utc_now()
        self.storage.update_run(run)
        return run

    def _audit(
        self,
        run_id: str,
        event_type: str,
        step_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.storage.record_audit(
            AuditEvent(run_id=run_id, event_type=event_type, step_id=step_id, payload=payload or {})
        )
