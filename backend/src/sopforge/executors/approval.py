"""Pause a workflow with an editable, unwrapped business payload."""

from sopforge.domain.errors import StepExecutionError

from ._values import flag, structured
from .base import ExecutionContext, StepExecutor, StepResult


class HumanApprovalExecutor(StepExecutor):
    step_type = "approval"

    @staticmethod
    def allows_edit(config: dict) -> bool:
        return flag(config, "allow_edit")

    async def execute(self, context: ExecutionContext) -> StepResult:
        config = context.resolved_config
        payload = structured(config.get("review_payload", context.inputs))
        prompt = config.get("prompt") or f"请审核「{context.step.name}」"
        checklist = structured(config.get("checklist", []))
        if not isinstance(checklist, list):
            raise StepExecutionError("checklist must be a list")
        if checklist:
            prompt += "\n" + "\n".join(f"- [ ] {item}" for item in checklist)
        if not self.allows_edit(config):
            prompt += "\n本次审核仅可通过或驳回，不允许编辑。"
        # WorkflowRunner uses the ticket payload verbatim when approved without edits.
        return StepResult(
            output=payload,
            pause_for_approval=True,
            approval_prompt=prompt,
            approval_payload=payload,
        )
