"""Typed exceptions raised by SOPForge."""


class SOPForgeError(Exception):
    """Base exception for expected SOPForge errors."""


class WorkflowValidationError(SOPForgeError):
    """A workflow definition or input payload is invalid."""


class CycleDetectedError(WorkflowValidationError):
    """A workflow dependency graph contains a cycle."""

    def __init__(self, nodes: list[str] | tuple[str, ...]) -> None:
        self.nodes = list(nodes)
        super().__init__(f"Cycle detected involving nodes: {', '.join(self.nodes)}")


class InvalidStateTransitionError(SOPForgeError):
    """A state machine transition is not allowed."""

    def __init__(self, entity: str, current: object, target: object) -> None:
        self.entity = entity
        self.current = current
        self.target = target
        super().__init__(f"Invalid {entity} transition from {current!s} to {target!s}")


class BudgetExceededError(SOPForgeError):
    """A run exceeded its configured cost budget."""


class StepExecutionError(SOPForgeError):
    """A step executor failed after its retry policy was exhausted."""


class ResourceNotFoundError(SOPForgeError):
    """A requested persisted or registered resource does not exist."""


class TemplateRenderError(SOPForgeError):
    """A workflow template could not be rendered safely."""
