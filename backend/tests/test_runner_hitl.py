from __future__ import annotations

import asyncio
import math
from collections import defaultdict
from pathlib import Path

import pytest
from pydantic import ValidationError

from sopforge.config import Settings
from sopforge.domain.errors import WorkflowValidationError
from sopforge.domain.models import RunStatus, StepSpec, StepStatus, WorkflowSpec
from sopforge.engine.runner import WorkflowRunner
from sopforge.executors.base import ExecutionContext, StepExecutor, StepResult
from sopforge.executors.registry import ExecutorRegistry
from sopforge.storage import Storage


class FakeExecutor(StepExecutor):
    def __init__(self) -> None:
        self.calls: defaultdict[str, int] = defaultdict(int)
        self.failures: dict[str, int] = {}
        self.pause: set[str] = set()
        self.costs: dict[str, float] = {}
        self.contexts: dict[str, ExecutionContext] = {}
        self.started: dict[str, float] = {}

    async def execute(self, context: ExecutionContext) -> StepResult:
        self.calls[context.step.id] += 1
        self.contexts[context.step.id] = context
        if (
            context.step.id in self.failures
            and self.calls[context.step.id] <= self.failures[context.step.id]
        ):
            raise RuntimeError("temporary failure")
        if context.step.id in self.pause:
            return StepResult(
                output={"draft": context.step.config.get("draft", "draft")},
                cost_usd=self.costs.get(context.step.id, 0.0),
                pause_for_approval=True,
                approval_prompt="Review this",
                approval_payload={"draft": "original"},
            )
        return StepResult(
            output={
                "value": context.step.config.get("value", context.step.id),
                "seen": context.steps,
            },
            cost_usd=self.costs.get(context.step.id, 0.0),
        )


def make_workflow(*, budget: float = 5.0, hitl: bool = False) -> WorkflowSpec:
    steps = [
        StepSpec(id="a", name="A", type="test", config={"value": "a"}),
        StepSpec(id="b", name="B", type="test", depends_on=["a"], config={"value": "b"}),
        StepSpec(id="c", name="C", type="test", depends_on=["a"], config={"value": "c"}),
    ]
    if hitl:
        steps = [
            StepSpec(id="review", name="Review", type="test"),
            StepSpec(
                id="after",
                name="After",
                type="test",
                depends_on=["review"],
                config={"value": "{{ steps.review.output.draft }}"},
            ),
        ]
    return WorkflowSpec(id="wf", name="Workflow", budget_usd=budget, steps=steps)


def make_runner(path: Path, executor: FakeExecutor) -> tuple[WorkflowRunner, Storage]:
    storage = Storage(path)
    registry = ExecutorRegistry({"test": executor})
    return WorkflowRunner(storage, registry, Settings(db_path=str(path))), storage


@pytest.mark.asyncio
async def test_parallel_layers_and_condition_skip(database_path: Path) -> None:
    executor = FakeExecutor()
    workflow = make_workflow()
    workflow.steps[2].condition = False
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    assert run.status == RunStatus.SUCCEEDED
    assert executor.calls["a"] == executor.calls["b"] == 1
    assert executor.calls["c"] == 0
    assert storage.get_step_execution(run.run_id, "c").status == StepStatus.SKIPPED
    storage.close()


@pytest.mark.asyncio
async def test_retry_and_exhaustion(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.failures["a"] = 1
    workflow = make_workflow()
    workflow.steps[0].retry.max_attempts = 2
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    assert run.status == RunStatus.SUCCEEDED
    assert executor.calls["a"] == 2
    storage.close()

    executor = FakeExecutor()
    executor.failures["a"] = 5
    workflow.steps[0].retry.max_attempts = 2
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    assert run.status == RunStatus.FAILED
    assert executor.calls["a"] == 2
    storage.close()


@pytest.mark.asyncio
async def test_budget_hitl_approval_with_edit_and_restart(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.pause.add("review")
    workflow = make_workflow(hitl=True)
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    assert run.status == RunStatus.WAITING_APPROVAL
    ticket = storage.list_approval_tickets(run.run_id)[0]
    run = await runner.resolve_approval(
        ticket.ticket_id, workflow, "approved", edited_payload={"draft": "edited"}
    )
    assert run.status == RunStatus.SUCCEEDED
    assert storage.get_step_execution(run.run_id, "after").output["seen"]["review"] == {
        "draft": "edited"
    }
    assert len(storage.list_audit_events(run.run_id)) >= 5
    storage.close()

    restarted = Storage(database_path)
    assert restarted.get_run(run.run_id).status == RunStatus.SUCCEEDED
    assert restarted.list_audit_events(run.run_id)
    restarted.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("allow_edit", "inputs"),
    [(False, {}), ("{{ inputs.allow_edit }}", {"allow_edit": "false"})],
)
async def test_approval_edit_requires_allow_edit_and_preserves_pending_ticket(
    database_path: Path, allow_edit: bool | str, inputs: dict[str, str]
) -> None:
    executor = FakeExecutor()
    executor.pause.add("review")
    workflow = make_workflow(hitl=True)
    workflow.steps[0].config["allow_edit"] = allow_edit
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow, inputs)
    ticket = storage.list_approval_tickets(run.run_id)[0]

    with pytest.raises(WorkflowValidationError, match="不允许编辑"):
        await runner.resolve_approval(
            ticket.ticket_id,
            workflow,
            "approved",
            edited_payload={"draft": "edited"},
            auto_resume=False,
        )

    pending = storage.get_approval_ticket(ticket.ticket_id)
    assert pending.status.value == "pending"
    assert pending.decision is None
    assert storage.get_step_execution(run.run_id, "review").status == StepStatus.WAITING_APPROVAL
    storage.close()


@pytest.mark.asyncio
async def test_concurrent_resume_executes_once(database_path: Path) -> None:
    class MeteredExecutor(FakeExecutor):
        async def execute(self, context: ExecutionContext) -> StepResult:
            result = await super().execute(context)
            if context.step.id == "after":
                result.tokens_used = 16
            return result

    executor = MeteredExecutor()
    executor.pause.add("review")
    executor.costs = {"review": 0.25, "after": 0.125}
    workflow = make_workflow(hitl=True)
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    ticket = storage.list_approval_tickets(run.run_id)[0]
    await runner.resolve_approval(ticket.ticket_id, workflow, "approved", auto_resume=False)

    results = await asyncio.gather(
        runner.resume_run(run.run_id, workflow), runner.resume_run(run.run_id, workflow)
    )

    assert executor.calls == {"review": 1, "after": 1}
    assert all(result.status == RunStatus.SUCCEEDED for result in results)
    assert storage.get_run(run.run_id).total_cost_usd == 0.375
    assert storage.get_step_execution(run.run_id, "after").tokens_used == 16
    storage.close()


@pytest.mark.asyncio
async def test_reject_and_cancel(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.pause.add("review")
    workflow = make_workflow(hitl=True)
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    ticket = storage.list_approval_tickets(run.run_id)[0]
    run = await runner.resolve_approval(
        ticket.ticket_id, workflow, "rejected", comment="Needs changes"
    )
    assert run.status == RunStatus.FAILED
    assert run.reviewer_comment == "Needs changes"
    storage.close()

    executor = FakeExecutor()
    executor.pause.add("review")
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    run = await runner.cancel_run(run.run_id)
    assert run.status == RunStatus.CANCELLED
    assert storage.list_approval_tickets(run.run_id)[0].decision == "cancelled"
    storage.close()


@pytest.mark.asyncio
async def test_resume_reuses_successful_upstream(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.failures["b"] = 1
    workflow = make_workflow()
    workflow.steps[1].retry.max_attempts = 1
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    assert run.status == RunStatus.FAILED
    assert executor.calls["a"] == 1
    executor.failures["b"] = 0
    run = await runner.resume_run(run.run_id, workflow)
    assert run.status == RunStatus.SUCCEEDED
    assert executor.calls["a"] == 1
    assert executor.calls["b"] == 2
    storage.close()


@pytest.mark.asyncio
async def test_executor_receives_rendered_step_and_resolved_config(database_path: Path) -> None:
    executor = FakeExecutor()
    workflow = make_workflow()
    workflow.steps[0].config = {
        "value": "{{ inputs.name }}",
        "nested": {"label": "{{ inputs.name }}"},
    }
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow, {"name": "Ada"})

    assert run.status == RunStatus.SUCCEEDED
    context = executor.contexts["a"]
    assert context.resolved_config == {"value": "Ada", "nested": {"label": "Ada"}}
    assert context.step.config == context.resolved_config
    assert storage.get_step_execution(run.run_id, "a").resolved_config == context.resolved_config
    storage.close()


@pytest.mark.asyncio
async def test_wave_failure_wins_and_closes_parallel_approval(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.failures["failed"] = 1
    executor.pause.add("review")
    workflow = WorkflowSpec(
        id="wave-failure",
        name="Wave failure",
        steps=[
            StepSpec(id="failed", name="Failed", type="test"),
            StepSpec(id="review", name="Review", type="test"),
        ],
    )
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow)

    assert run.status == RunStatus.FAILED
    assert storage.get_step_execution(run.run_id, "failed").status == StepStatus.FAILED
    assert storage.get_step_execution(run.run_id, "review").status == StepStatus.FAILED
    ticket = storage.list_approval_tickets(run.run_id)[0]
    assert ticket.status.value == "rejected"
    assert ticket.decision == "wave_failed"
    assert storage.list_approval_tickets(run.run_id, pending_only=True) == []
    storage.close()


@pytest.mark.asyncio
async def test_wave_costs_are_summed_before_budget_decision(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.costs.update({"left": 0.8, "right": 0.8})
    workflow = WorkflowSpec(
        id="wave-cost",
        name="Wave cost",
        budget_usd=1.0,
        steps=[
            StepSpec(id="left", name="Left", type="test"),
            StepSpec(id="right", name="Right", type="test"),
        ],
    )
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow)

    assert run.status == RunStatus.FAILED
    assert run.total_cost_usd == pytest.approx(1.6)
    assert storage.get_step_execution(run.run_id, "left").status == StepStatus.SUCCEEDED
    assert storage.get_step_execution(run.run_id, "right").status == StepStatus.SUCCEEDED
    assert any(
        event.event_type == "budget_exceeded"
        for event in storage.list_audit_events(run.run_id)
    )
    storage.close()


@pytest.mark.asyncio
async def test_parallel_approvals_reuse_pending_tickets_until_all_approved(
    database_path: Path,
) -> None:
    executor = FakeExecutor()
    executor.pause.update({"review_a", "review_b"})
    workflow = WorkflowSpec(
        id="two-reviews",
        name="Two reviews",
        steps=[
            StepSpec(id="review_a", name="Review A", type="test"),
            StepSpec(id="review_b", name="Review B", type="test"),
            StepSpec(
                id="after",
                name="After",
                type="test",
                depends_on=["review_a", "review_b"],
            ),
        ],
    )
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow)
    tickets = {ticket.step_id: ticket for ticket in storage.list_approval_tickets(run.run_id)}
    assert run.status == RunStatus.WAITING_APPROVAL
    assert set(tickets) == {"review_a", "review_b"}

    run = await runner.resolve_approval(tickets["review_a"].ticket_id, workflow, "approved")
    assert run.status == RunStatus.WAITING_APPROVAL
    assert executor.calls["review_a"] == 1
    assert executor.calls["review_b"] == 1
    assert len(storage.list_approval_tickets(run.run_id)) == 2
    assert storage.get_step_execution(run.run_id, "review_b").status == StepStatus.WAITING_APPROVAL

    run = await runner.resolve_approval(tickets["review_b"].ticket_id, workflow, "approved")
    assert run.status == RunStatus.SUCCEEDED
    assert executor.calls["review_a"] == 1
    assert executor.calls["review_b"] == 1
    assert executor.calls["after"] == 1
    storage.close()


@pytest.mark.asyncio
async def test_rejected_approval_closes_other_pending_wave_tickets(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.pause.update({"review_a", "review_b"})
    workflow = WorkflowSpec(
        id="reject-two-reviews",
        name="Reject two reviews",
        steps=[
            StepSpec(id="review_a", name="Review A", type="test"),
            StepSpec(id="review_b", name="Review B", type="test"),
        ],
    )
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    tickets = {ticket.step_id: ticket for ticket in storage.list_approval_tickets(run.run_id)}

    run = await runner.resolve_approval(
        tickets["review_a"].ticket_id,
        workflow,
        "rejected",
        comment="Reject this wave",
    )

    assert run.status == RunStatus.FAILED
    assert storage.list_approval_tickets(run.run_id, pending_only=True) == []
    assert storage.get_step_execution(run.run_id, "review_b").status == StepStatus.FAILED
    storage.close()


@pytest.mark.asyncio
async def test_template_render_error_fails_step_and_run(database_path: Path) -> None:
    executor = FakeExecutor()
    workflow = WorkflowSpec(
        id="bad-template",
        name="Bad template",
        steps=[
            StepSpec(
                id="bad",
                name="Bad",
                type="test",
                config={"value": "{{ inputs.does_not_exist }}"},
            )
        ],
    )
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow)

    execution = storage.get_step_execution(run.run_id, "bad")
    assert run.status == RunStatus.FAILED
    assert execution.status == StepStatus.FAILED
    assert "TemplateRenderError" in execution.error
    assert executor.calls["bad"] == 0
    storage.close()


@pytest.mark.parametrize("cost", [-1.0, math.nan, math.inf, -math.inf])
def test_step_result_rejects_invalid_cost(cost: float) -> None:
    with pytest.raises(ValidationError):
        StepResult(cost_usd=cost)


@pytest.mark.asyncio
async def test_invalid_metrics_from_executor_fail_without_success_output(
    database_path: Path,
) -> None:
    class InvalidMetricsExecutor(StepExecutor):
        async def execute(self, context: ExecutionContext) -> StepResult:
            return StepResult.model_construct(
                output={"should_not": "persist"},
                tokens_used=-1,
                cost_usd=math.nan,
            )

    workflow = WorkflowSpec(
        id="invalid-metrics",
        name="Invalid metrics",
        steps=[StepSpec(id="bad", name="Bad", type="invalid")],
    )
    storage = Storage(database_path)
    runner = WorkflowRunner(
        storage,
        ExecutorRegistry({"invalid": InvalidMetricsExecutor()}),
        Settings(db_path=str(database_path)),
    )

    run = await runner.start_run(workflow)

    execution = storage.get_step_execution(run.run_id, "bad")
    assert run.status == RunStatus.FAILED
    assert execution.status == StepStatus.FAILED
    assert execution.output is None
    assert "non-negative" in execution.error or "finite" in execution.error
    storage.close()


@pytest.mark.asyncio
async def test_budget_failure_transitions_running_step_and_discards_output(
    database_path: Path,
) -> None:
    executor = FakeExecutor()
    executor.costs["expensive"] = 2.0
    workflow = WorkflowSpec(
        id="budget-step",
        name="Budget step",
        budget_usd=1.0,
        steps=[StepSpec(id="expensive", name="Expensive", type="test")],
    )
    runner, storage = make_runner(database_path, executor)

    run = await runner.start_run(workflow)

    execution = storage.get_step_execution(run.run_id, "expensive")
    assert run.status == RunStatus.FAILED
    assert execution.status == StepStatus.FAILED
    assert execution.output is None
    assert execution.cost_usd == 2.0
    storage.close()


@pytest.mark.asyncio
async def test_concurrent_approval_resolution_is_atomic(database_path: Path) -> None:
    executor = FakeExecutor()
    executor.pause.add("review")
    workflow = make_workflow(hitl=True)
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)
    ticket = storage.list_approval_tickets(run.run_id)[0]

    results = await asyncio.gather(
        runner.resolve_approval(ticket.ticket_id, workflow, "approved", auto_resume=False),
        runner.resolve_approval(ticket.ticket_id, workflow, "approved", auto_resume=False),
        return_exceptions=True,
    )

    assert sum(isinstance(result, WorkflowValidationError) for result in results) == 1
    assert sum(not isinstance(result, Exception) for result in results) == 1
    storage.close()


@pytest.mark.asyncio
async def test_cancel_marks_waiting_steps_and_removes_global_pending_tickets(
    database_path: Path,
) -> None:
    executor = FakeExecutor()
    executor.pause.add("review")
    workflow = make_workflow(hitl=True)
    runner, storage = make_runner(database_path, executor)
    run = await runner.start_run(workflow)

    run = await runner.cancel_run(run.run_id)

    assert run.status == RunStatus.CANCELLED
    assert storage.get_step_execution(run.run_id, "review").status == StepStatus.CANCELLED
    assert storage.get_step_execution(run.run_id, "after").status == StepStatus.CANCELLED
    assert storage.list_approval_tickets(run_id=None, pending_only=True) == []
    storage.close()


@pytest.mark.asyncio
async def test_cancel_does_not_allow_inflight_step_to_write_success(database_path: Path) -> None:
    class BlockingExecutor(StepExecutor):
        def __init__(self) -> None:
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        async def execute(self, context: ExecutionContext) -> StepResult:
            self.started.set()
            await self.release.wait()
            return StepResult(output={"done": True})

    executor = BlockingExecutor()
    workflow = WorkflowSpec(
        id="cancel-running",
        name="Cancel running",
        steps=[StepSpec(id="blocked", name="Blocked", type="blocking")],
    )
    storage = Storage(database_path)
    runner = WorkflowRunner(
        storage,
        ExecutorRegistry({"blocking": executor}),
        Settings(db_path=str(database_path)),
    )
    task = asyncio.create_task(runner.start_run(workflow))
    await asyncio.wait_for(executor.started.wait(), timeout=1)
    run = storage.list_runs()[0]

    try:
        cancelled = await asyncio.wait_for(runner.cancel_run(run.run_id), timeout=1)
    finally:
        executor.release.set()
        finished = await task

    assert cancelled.status == RunStatus.CANCELLED
    assert finished.status == RunStatus.CANCELLED
    assert storage.get_step_execution(run.run_id, "blocked").status == StepStatus.CANCELLED
    storage.close()
