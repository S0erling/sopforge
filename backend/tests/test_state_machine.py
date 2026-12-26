from __future__ import annotations

import pytest

from sopforge.domain.errors import InvalidStateTransitionError
from sopforge.domain.models import RunStatus, StepStatus
from sopforge.domain.state_machine import assert_run_transition, assert_step_transition


def test_legal_run_transitions() -> None:
    legal = {
        RunStatus.PENDING: [RunStatus.RUNNING, RunStatus.CANCELLED],
        RunStatus.RUNNING: [
            RunStatus.WAITING_APPROVAL,
            RunStatus.SUCCEEDED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
        ],
        RunStatus.WAITING_APPROVAL: [RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED],
        RunStatus.FAILED: [RunStatus.RUNNING, RunStatus.CANCELLED],
    }
    for current, targets in legal.items():
        for target in targets:
            assert_run_transition(current, target)


def test_legal_step_transitions() -> None:
    legal = {
        StepStatus.PENDING: [StepStatus.RUNNING, StepStatus.SKIPPED, StepStatus.FAILED],
        StepStatus.RUNNING: [
            StepStatus.WAITING_APPROVAL,
            StepStatus.SUCCEEDED,
            StepStatus.FAILED,
            StepStatus.SKIPPED,
        ],
        StepStatus.WAITING_APPROVAL: [StepStatus.SUCCEEDED, StepStatus.FAILED, StepStatus.SKIPPED],
        StepStatus.FAILED: [StepStatus.RUNNING, StepStatus.SKIPPED],
    }
    for current, targets in legal.items():
        for target in targets:
            assert_step_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (RunStatus.PENDING, RunStatus.SUCCEEDED),
        (RunStatus.SUCCEEDED, RunStatus.RUNNING),
        (StepStatus.PENDING, StepStatus.SUCCEEDED),
        (StepStatus.SUCCEEDED, StepStatus.RUNNING),
    ],
)
def test_illegal_transitions_raise(
    current: RunStatus | StepStatus, target: RunStatus | StepStatus
) -> None:
    function = assert_run_transition if isinstance(current, RunStatus) else assert_step_transition
    with pytest.raises(InvalidStateTransitionError):
        function(current, target)
