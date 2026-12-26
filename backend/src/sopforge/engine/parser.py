"""Workflow YAML parsing and safe Jinja template helpers."""

from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import Any

import yaml
from jinja2 import StrictUndefined, UndefinedError
from jinja2.sandbox import SandboxedEnvironment
from pydantic import ValidationError

from sopforge.domain.errors import TemplateRenderError, WorkflowValidationError
from sopforge.domain.models import InputFieldSpec, WorkflowSpec

_TEMPLATE_ENV = SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)


def parse_workflow_yaml(source: str) -> WorkflowSpec:
    try:
        data = yaml.safe_load(source)
    except yaml.YAMLError as exc:
        raise WorkflowValidationError(f"Invalid workflow YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise WorkflowValidationError("Workflow YAML must contain a mapping at its root")
    return parse_workflow_dict(data)


def parse_workflow_dict(data: Mapping[str, Any]) -> WorkflowSpec:
    if not isinstance(data, Mapping):
        raise WorkflowValidationError("Workflow definition must be a mapping")
    try:
        return WorkflowSpec.model_validate(dict(data))
    except ValidationError as exc:
        raise WorkflowValidationError(str(exc)) from exc


def _field_spec(name: str, spec: InputFieldSpec | Mapping[str, Any]) -> InputFieldSpec:
    if isinstance(spec, InputFieldSpec):
        return spec
    return InputFieldSpec.model_validate({"name": name, **dict(spec)})


def validate_inputs(workflow: WorkflowSpec, inputs: Mapping[str, Any] | None) -> dict[str, Any]:
    supplied = dict(inputs or {})
    result: dict[str, Any] = {}
    for name, raw_spec in workflow.inputs_schema.items():
        spec = _field_spec(name, raw_spec)
        if name in supplied:
            result[name] = supplied[name]
        elif spec.default is not None:
            result[name] = spec.default
        elif spec.required:
            raise WorkflowValidationError(f"Missing required input '{name}'")
    unknown = sorted(set(supplied) - set(workflow.inputs_schema))
    result.update({name: supplied[name] for name in unknown})
    return result


def render_template_value(value: Any, context: Mapping[str, Any]) -> Any:
    """Render strings recursively with a sandboxed, strict Jinja environment."""

    if isinstance(value, str):
        try:
            return _TEMPLATE_ENV.from_string(value).render(**dict(context))
        except (UndefinedError, Exception) as exc:
            if isinstance(exc, TemplateRenderError):
                raise
            raise TemplateRenderError(f"Unable to render template: {exc}") from exc
    if isinstance(value, list):
        return [render_template_value(item, context) for item in value]
    if isinstance(value, tuple):
        return tuple(render_template_value(item, context) for item in value)
    if isinstance(value, dict):
        return {
            render_template_value(key, context): render_template_value(item, context)
            for key, item in value.items()
        }
    return value


def evaluate_condition(condition: str | bool | None, context: Mapping[str, Any]) -> bool:
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    expression = condition.strip()
    if not expression:
        return True
    try:
        if "{{" in expression or "{%" in expression:
            rendered = render_template_value(expression, context).strip()
        else:
            rendered = (
                _TEMPLATE_ENV.from_string("{{ " + expression + " }}")
                .render(**dict(context))
                .strip()
            )
    except Exception as exc:
        if isinstance(exc, TemplateRenderError):
            raise
        raise TemplateRenderError(f"Unable to evaluate condition: {exc}") from exc
    if rendered.lower() in {"false", "0", "no", "off", "none", "null", ""}:
        return False
    if rendered.lower() in {"true", "1", "yes", "on"}:
        return True
    try:
        parsed = ast.literal_eval(rendered)
    except (SyntaxError, ValueError):
        return bool(rendered)
    return bool(parsed)
