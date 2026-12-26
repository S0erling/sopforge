"""Explicit state transition rules for runs and steps."""

from __future__ import annotations

from .errors import InvalidStateTransitionError
from .models import RunStatus, StepStatus

ALLOWED_RUN_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.PENDING: {RunStatus.RUNNING, RunStatus.CANCELLED},
    RunStatus.RUNNING: {
        RunStatus.WAITING_APPROVAL,
        RunStatus.SUCCEEDED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    },
    RunStatus.WAITING_APPROVAL: {
        RunStatus.RUNNING,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
    },
    RunStatus.SUCCEEDED: set(),
    RunStatus.FAILED: {RunStatus.RUNNING, RunStatus.CANCELLED},
    RunStatus.CANCELLED: set(),
}

ALLOWED_STEP_TRANSITIONS: dict[StepStatus, set[StepStatus]] = {
    StepStatus.PENDING: {
        StepStatus.RUNNING,
        StepStatus.SKIPPED,
        StepStatus.FAILED,
        StepStatus.CANCELLED,
    },
    StepStatus.RUNNING: {
        StepStatus.WAITING_APPROVAL,
        StepStatus.SUCCEEDED,
        StepStatus.FAILED,
        StepStatus.SKIPPED,
        StepStatus.CANCELLED,
    },
    StepStatus.WAITING_APPROVAL: {
        StepStatus.SUCCEEDED,
        StepStatus.FAILED,
        StepStatus.SKIPPED,
        StepStatus.CANCELLED,
    },
    StepStatus.SUCCEEDED: set(),
    StepStatus.FAILED: {StepStatus.RUNNING, StepStatus.SKIPPED},
    StepStatus.SKIPPED: set(),
}


def assert_run_transition(current: RunStatus | str, target: RunStatus | str) -> None:
    current_status = RunStatus(current)
    target_status = RunStatus(target)
    if target_status not in ALLOWED_RUN_TRANSITIONS[current_status]:
        raise InvalidStateTransitionError("run", current_status.value, target_status.value)


def assert_step_transition(current: StepStatus | str, target: StepStatus | str) -> None:
    current_status = StepStatus(current)
    target_status = StepStatus(target)
    if target_status not in ALLOWED_STEP_TRANSITIONS[current_status]:
        raise InvalidStateTransitionError("step", current_status.value, target_status.value)
