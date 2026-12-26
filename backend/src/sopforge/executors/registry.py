"""Runtime registry for step executors."""

from __future__ import annotations

from collections.abc import Iterable

from sopforge.domain.errors import ResourceNotFoundError

from .base import StepExecutor


class ExecutorRegistry:
    def __init__(self, executors: dict[str, StepExecutor] | None = None) -> None:
        self._executors: dict[str, StepExecutor] = {}
        for name, executor in (executors or {}).items():
            self.register(name, executor)

    def register(self, step_type: str, executor: StepExecutor) -> None:
        if not isinstance(executor, StepExecutor):
            raise TypeError("executor must be a StepExecutor")
        self._executors[step_type] = executor

    def get(self, step_type: str) -> StepExecutor:
        try:
            return self._executors[step_type]
        except KeyError as exc:
            raise ResourceNotFoundError(
                f"No executor registered for step type '{step_type}'"
            ) from exc

    def list_types(self) -> list[str]:
        return sorted(self._executors)

    def __contains__(self, step_type: str) -> bool:
        return step_type in self._executors

    def __iter__(self) -> Iterable[str]:
        return iter(self._executors)
