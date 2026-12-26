"""Cost, outcome and time-saved metrics for the workbench."""

from collections import Counter, defaultdict
from datetime import UTC, date
from math import fsum

from fastapi import APIRouter

from sopforge.api.deps import Services
from sopforge.api.schemas import AnalyticsOverviewResponse, DailyMetric, RunSummary, WorkflowMetrics
from sopforge.domain.models import RunStatus

from .runs import run_summaries

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _metrics(runs: list[RunSummary]) -> dict[str, int | float]:
    counts = Counter(run.status for run in runs)
    minutes = sum(
        run.estimated_manual_minutes or 0 for run in runs if run.status == RunStatus.SUCCEEDED
    )
    return {
        "total_runs": len(runs),
        "succeeded_runs": counts[RunStatus.SUCCEEDED],
        "failed_runs": counts[RunStatus.FAILED],
        "waiting_approval_runs": counts[RunStatus.WAITING_APPROVAL],
        "running_runs": counts[RunStatus.RUNNING],
        "cancelled_runs": counts[RunStatus.CANCELLED],
        "success_rate": counts[RunStatus.SUCCEEDED] / len(runs) if runs else 0,
        "pending_approvals": sum(run.pending_approvals_count for run in runs),
        "total_cost_usd": fsum(run.total_cost_usd for run in runs),
        "total_tokens": sum(run.total_tokens for run in runs),
        "estimated_hours_saved": minutes / 60,
    }


@router.get("/overview")
def overview(services: Services) -> AnalyticsOverviewResponse:
    runs = run_summaries(services.storage)
    workflows: dict[str, list[RunSummary]] = defaultdict(list)
    days: dict[date, list[RunSummary]] = defaultdict(list)
    for run in runs:
        workflows[run.workflow_id].append(run)
        days[run.created_at.astimezone(UTC).date()].append(run)
    return AnalyticsOverviewResponse(
        **_metrics(runs),
        by_workflow=[
            WorkflowMetrics(
                workflow_id=workflow_id,
                workflow_name=group[0].workflow_name,
                workflow_category=group[0].workflow_category,
                **_metrics(group),
            )
            for workflow_id, group in sorted(workflows.items())
        ],
        daily_trend=[
            DailyMetric(date=day, **_metrics(group)) for day, group in sorted(days.items())
        ],
    )
