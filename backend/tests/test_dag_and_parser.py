from __future__ import annotations

import pytest

from sopforge.domain.errors import CycleDetectedError, TemplateRenderError, WorkflowValidationError
from sopforge.engine.dag import build_dag_plan
from sopforge.engine.parser import (
    evaluate_condition,
    parse_workflow_dict,
    render_template_value,
    validate_inputs,
)
from sopforge.engine.quality import evaluate_quality_rules


def workflow_data() -> dict:
    return {
        "id": "demo",
        "name": "Demo",
        "inputs_schema": {
            "name": {"type": "string", "required": True},
            "tone": {"default": "warm"},
        },
        "steps": [
            {"id": "a", "name": "A", "type": "mock"},
            {"id": "b", "name": "B", "type": "mock", "depends_on": ["a"]},
            {"id": "c", "name": "C", "type": "mock", "depends_on": ["a"]},
            {"id": "d", "name": "D", "type": "mock", "depends_on": ["b", "c"]},
        ],
    }


def test_dag_layers_are_deterministic() -> None:
    plan = build_dag_plan(parse_workflow_dict(workflow_data()))
    assert plan.topological_order == ["a", "b", "c", "d"]
    assert plan.layers == [["a"], ["b", "c"], ["d"]]
    assert plan.downstream_of("a") == ["b", "c"]


def test_dag_rejects_unknown_dependency_and_cycles() -> None:
    data = workflow_data()
    data["steps"][1]["depends_on"] = ["unknown"]
    with pytest.raises(WorkflowValidationError):
        build_dag_plan(parse_workflow_dict(data))
    data = workflow_data()
    data["steps"][0]["depends_on"] = ["d"]
    with pytest.raises(CycleDetectedError) as error:
        build_dag_plan(parse_workflow_dict(data))
    assert set(error.value.nodes) == {"a", "b", "c", "d"}


def test_deep_cycle_detection_is_iterative() -> None:
    node_count = 1500
    workflow = parse_workflow_dict(
        {
            "id": "deep-cycle",
            "name": "Deep cycle",
            "steps": [
                {
                    "id": f"step-{index}",
                    "name": f"Step {index}",
                    "type": "mock",
                    "depends_on": [f"step-{index - 1}"] if index else [f"step-{node_count - 1}"],
                }
                for index in range(node_count)
            ],
        }
    )

    with pytest.raises(CycleDetectedError) as error:
        build_dag_plan(workflow)
    assert len(error.value.nodes) == node_count


def test_input_defaults_and_required_validation() -> None:
    workflow = parse_workflow_dict(workflow_data())
    assert validate_inputs(workflow, {"name": "Ada"}) == {"name": "Ada", "tone": "warm"}
    with pytest.raises(WorkflowValidationError):
        validate_inputs(workflow, {})


def test_nested_template_rendering_and_strict_undefined() -> None:
    context = {
        "inputs": {"name": "Ada"},
        "steps": {"draft": {"title": "Hello"}},
        "meta": {"run": "r1"},
    }
    value = render_template_value(
        {"title": "{{ steps.draft.title }}", "items": ["{{ inputs.name }}", "{{ meta.run }}"]},
        context,
    )
    assert value == {"title": "Hello", "items": ["Ada", "r1"]}
    with pytest.raises(TemplateRenderError):
        render_template_value("{{ inputs.missing }}", context)


def test_condition_and_quality_rules() -> None:
    context = {"inputs": {"enabled": False, "kind": "paid"}}
    assert evaluate_condition("{{ inputs.enabled }}", context) is False
    assert evaluate_condition("inputs.kind == 'paid'", context) is True
    result = evaluate_quality_rules(
        {"text": "alpha beta", "items": [1, 2], "score": 0.9},
        {
            "required_fields": ["text"],
            "min_length": {"text": 5},
            "required_keywords": ["alpha"],
            "forbidden_phrases": ["spam"],
            "min_list_items": {"items": 2},
            "min_score": 0.8,
        },
    )
    assert result.passed is True
    assert result.score == 1.0
