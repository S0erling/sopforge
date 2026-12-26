"""Deterministic DAG planning for workflow steps."""

from __future__ import annotations

import heapq
from dataclasses import dataclass

from sopforge.domain.errors import CycleDetectedError, WorkflowValidationError
from sopforge.domain.models import WorkflowSpec


@dataclass(frozen=True)
class DAGPlan:
    topological_order: list[str]
    layers: list[list[str]]
    edges: dict[str, list[str]]

    def downstream_of(self, step_id: str) -> list[str]:
        return sorted(self.edges.get(step_id, []))


def build_dag_plan(workflow: WorkflowSpec) -> DAGPlan:
    step_ids = {step.id for step in workflow.steps}
    if len(step_ids) != len(workflow.steps):
        raise WorkflowValidationError("Workflow contains duplicate step IDs")
    edges: dict[str, list[str]] = {step_id: [] for step_id in step_ids}
    indegree = {step_id: 0 for step_id in step_ids}
    for step in workflow.steps:
        for dependency in step.depends_on:
            if dependency not in step_ids:
                raise WorkflowValidationError(
                    f"Step '{step.id}' depends on unknown step '{dependency}'"
                )
            edges[dependency].append(step.id)
            indegree[step.id] += 1
    for children in edges.values():
        children.sort()

    ready = [step_id for step_id, degree in indegree.items() if degree == 0]
    heapq.heapify(ready)
    order: list[str] = []
    layers: list[list[str]] = []
    while ready:
        current_layer = sorted(ready)
        ready = []
        for step_id in current_layer:
            order.append(step_id)
            for child in edges[step_id]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    heapq.heappush(ready, child)
        layers.append(current_layer)

    if len(order) != len(step_ids):
        # Kahn's algorithm leaves every node that is blocked by a cycle in
        # ``remaining``. Reporting that set is useful to callers and keeps
        # cycle detection iterative even for very deep dependency graphs.
        remaining = {step_id for step_id, degree in indegree.items() if degree > 0}
        raise CycleDetectedError(sorted(remaining))
    return DAGPlan(topological_order=order, layers=layers, edges=edges)
