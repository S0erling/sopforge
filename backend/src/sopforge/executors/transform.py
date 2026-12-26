"""Create distribution artifacts from a single approved payload."""

from __future__ import annotations

import json
from typing import Any

from jinja2 import PackageLoader, StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment

from sopforge.domain.errors import StepExecutionError

from ._values import structured
from .base import ArtifactDraft, ExecutionContext, StepExecutor, StepResult

_HTML = SandboxedEnvironment(
    loader=PackageLoader("sopforge.executors"), autoescape=True, undefined=StrictUndefined
)
_MARKDOWN = SandboxedEnvironment(autoescape=False, undefined=StrictUndefined)
_TEMPLATES = {
    "html_share_card": "share_card.html",
    "html_intel_digest": "intel_digest.html",
    "html_sow_proposal": "sow_proposal.html",
}


def _render(spec: dict, data: Any, context: ExecutionContext) -> ArtifactDraft:
    renderer = spec.get("renderer")
    name = spec.get("name") or spec.get("artifact_name")
    if not name:
        raise StepExecutionError("Each transform output needs a name")
    fields = data if isinstance(data, dict) else {}
    variables = {
        "data": data,
        "inputs": context.inputs,
        "steps": context.steps,
        "title": spec.get("title") or fields.get("title") or context.workflow.name,
        "summary": fields.get("summary", ""),
    }
    if renderer == "json_bundle":
        mime = "application/json"
        content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    elif renderer == "jinja_markdown":
        mime = "text/markdown"
        template = spec.get("template", "# {{ title }}\n\n{{ data }}")
        content = _MARKDOWN.from_string(template).render(**variables).strip()
    elif renderer in _TEMPLATES:
        mime = "text/html"
        content = _HTML.get_template(_TEMPLATES[renderer]).render(**variables)
    else:
        raise StepExecutionError(f"Unsupported transform renderer: {renderer}")
    if not content.strip():
        raise StepExecutionError(f"Empty artifact: {name}")
    return ArtifactDraft(
        name=name, content=content, mime_type=mime, metadata={"renderer": renderer}
    )


class TransformExecutor(StepExecutor):
    step_type = "transform"

    async def execute(self, context: ExecutionContext) -> StepResult:
        cfg = context.resolved_config
        data = structured(cfg.get("data", context.inputs))
        outputs = cfg.get("outputs", [cfg])
        if (
            not isinstance(outputs, list)
            or not outputs
            or not all(isinstance(s, dict) for s in outputs)
        ):
            raise StepExecutionError("outputs must be a non-empty list of render specifications")
        try:
            artifacts = [
                _render(spec, structured(spec["data"]) if "data" in spec else data, context)
                for spec in outputs
            ]
        except (TemplateError, ValueError, TypeError) as exc:
            raise StepExecutionError(f"Artifact rendering failed: {exc}") from exc
        manifest = [
            {"name": a.name, "mime_type": a.mime_type, "size_bytes": len(a.content.encode())}
            for a in artifacts
        ]
        summary = next((a.content for a in artifacts if a.mime_type == "text/markdown"), None)
        if not summary:
            summary = json.dumps(data, ensure_ascii=False)
        return StepResult(
            output={"artifacts": manifest, "summary": summary[:240]}, artifacts=artifacts
        )
