"""Evaluate a declarative quality gate before continuing a workflow."""

from sopforge.domain.errors import StepExecutionError
from sopforge.engine.quality import evaluate_quality_rules

from ._values import flag, structured
from .base import ExecutionContext, StepExecutor, StepResult


class QualityGateExecutor(StepExecutor):
    step_type = "quality_gate"

    async def execute(self, context: ExecutionContext) -> StepResult:
        config = context.resolved_config
        target = structured(config.get("target", context.inputs))
        rules = structured(config.get("rules", {}))
        if not isinstance(rules, (dict, list)):
            raise StepExecutionError("rules must be an object or array")
        try:
            report = evaluate_quality_rules(target, rules)
        except (TypeError, ValueError) as exc:
            raise StepExecutionError(f"Invalid quality rule or target: {exc}") from exc
        if not report.passed and flag(config, "fail_on_error"):
            details = "; ".join(
                f"{check.rule}: {check.message} (expected {check.expected!r})"
                for check in report.checks
                if not check.passed
            )
            raise StepExecutionError(f"Quality gate failed: {details}")
        return StepResult(output=report.model_dump(mode="json"))
