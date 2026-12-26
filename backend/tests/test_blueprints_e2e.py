"""Offline integration checks against the real runner and SQLite repositories."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sopforge.blueprints import (
    get_builtin_blueprint,
    get_builtin_blueprint_yaml,
    get_sample_inputs,
    load_builtin_blueprints,
    seed_builtin_blueprints,
)
from sopforge.config import Settings
from sopforge.domain.errors import ResourceNotFoundError
from sopforge.domain.models import RunStatus, StepStatus
from sopforge.engine import WorkflowRunner, build_dag_plan, parse_workflow_yaml
from sopforge.executors import create_default_registry
from sopforge.storage import Storage

CONTENT = "content-repurposing-sop"
INTEL = "competitor-intel-digest-sop"
SOW = "freelance-proposal-sop"


def make_runner(storage: Storage) -> WorkflowRunner:
    settings = Settings(llm_provider="mock", allow_remote_fetch=False, default_budget_usd=5.0)
    return WorkflowRunner(storage, create_default_registry(storage, settings), settings)


def test_resources_seed_and_parallel_plan() -> None:
    with Storage(":memory:") as storage:
        seed_builtin_blueprints(storage)
        seed_builtin_blueprints(storage)
        assert {w.id for w in storage.list_workflows()} == {CONTENT, INTEL, SOW}
        for workflow in load_builtin_blueprints():
            assert storage.get_workflow(workflow.id) == workflow
            assert parse_workflow_yaml(get_builtin_blueprint_yaml(workflow.id)) == workflow
        assert build_dag_plan(storage.get_workflow(CONTENT)).layers == [
            ["extract_insights"],
            ["draft_short_video", "draft_thread", "draft_wechat", "draft_xhs"],
            ["quality_check"],
            ["human_review"],
            ["export_distribution_pack"],
        ]
    with pytest.raises(ResourceNotFoundError):
        get_builtin_blueprint_yaml("../config.py")


@pytest.mark.parametrize(
    ("workflow_id", "step_id", "category", "minutes"),
    [
        (CONTENT, "human_review", "内容变现与代运营", 150),
        (INTEL, "editorial_approval", "行业情报与选品分析", 120),
        (SOW, "approve_quote", "独立开发与技术咨询", 180),
    ],
)
async def test_review_edit_restart_and_deliver(
    database_path: Path, workflow_id: str, step_id: str, category: str, minutes: int
) -> None:
    workflow = get_builtin_blueprint(workflow_id)
    assert (workflow.category, workflow.estimated_manual_minutes) == (category, minutes)
    inputs = get_sample_inputs(workflow_id)
    if workflow_id == CONTENT:
        inputs.update(topic="鲜花店临期花束预订", source_text="晚八点发出 17 份预订。取货扫码。")
        expected = [inputs["topic"], "17 份预订", "小红书", "短视频"]
    elif workflow_id == INTEL:
        inputs["items"][0]["title"] = "青榕发布新品价格表"
        expected = [inputs["industry"], inputs["items"][0]["title"], "699 元"]
    else:
        inputs.update(client_name="山禾实验室", daily_rate_cny=2100, timeline_weeks=5)
        expected = [inputs["client_name"], inputs["project_name"], "27300", "2100"]
    with Storage(database_path) as store:
        run = await make_runner(store).start_run(workflow, inputs)
        assert run.status == RunStatus.WAITING_APPROVAL, run.error
        assert not store.list_artifacts(run.run_id)
        (ticket,) = store.list_approval_tickets(run.run_id, pending_only=True)
        assert ticket.step_id == step_id and "[ ]" in ticket.prompt
        assert ticket.payload == store.get_step_execution(run.run_id, step_id).output
        assert store.get_step_execution(run.run_id, workflow.steps[-3].id).output["passed"]
        assert 0 < run.total_cost_usd < run.budget_usd
        edited = {**ticket.payload, "editor_note": "二审已核对 <script>alert(1)</script> {{ 2+2 }}"}
        edited["title"] += "（客户确认版）"
        if workflow_id == SOW:
            assert edited["quote_cny"] == sum(p["amount_cny"] for p in edited["wbs"])
            assert edited["timeline_weeks"] == 5
    with Storage(database_path) as store:
        result = await make_runner(store).resolve_approval(
            ticket.ticket_id, store.get_workflow(workflow_id), "approved", "可交付", edited
        )
        assert result.status == RunStatus.SUCCEEDED, result.error
        assert result.total_cost_usd == run.total_cost_usd
        assert result.context["steps"][step_id] == edited
        assert not store.list_approval_tickets(run.run_id, pending_only=True)
        assert store.get_approval_ticket(ticket.ticket_id).reviewer_comment == "可交付"
        assert all(
            s.attempt == 1 and s.status == StepStatus.SUCCEEDED
            for s in store.list_step_executions(run.run_id)
        )
        artifacts = store.list_artifacts(run.run_id)
        assert len(artifacts) == 3
        files = {Path(a.name).suffix: a.content for a in artifacts}
        assert set(files) == {".md", ".html", ".json"}
        assert json.loads(files[".json"]) == edited
        for text in files.values():
            assert "客户确认版" in text and "二审已核对" in text and "{{ 2+2 }}" in text
            assert expected[0] in text and expected[1] in text
        for ext in (".html", ".md"):
            assert all(term in files[ext] for term in expected)
        assert "<script>" not in files[".html"] and "&lt;script&gt;" in files[".html"]
        assert "@media print" in files[".html"]


async def test_competitor_changes_across_runs(database_path: Path) -> None:
    workflow = get_builtin_blueprint(INTEL)
    with Storage(database_path) as store:
        runner = make_runner(store)
        first = await runner.start_run(workflow, get_sample_inputs(INTEL))
        (ticket,) = store.list_approval_tickets(first.run_id)
        assert (
            await runner.resolve_approval(ticket.ticket_id, workflow, "approved")
        ).status == "succeeded"
        second_inputs = get_sample_inputs(INTEL)
        items = second_inputs["items"]
        items[0]["summary"] = "三仓版月费回调至 799 元。"
        removed = items.pop()
        items.append({"id": "new", "title": "海桥发布批量订货功能"})
        second = await runner.start_run(workflow, second_inputs)
        assert second.status == RunStatus.WAITING_APPROVAL, second.error
        diff = second.context["steps"]["collect_signals"]["diff"]
        assert [entry["id"] for entry in diff["added"]] == ["new"]
        assert [entry["id"] for entry in diff["removed"]] == [removed["id"]]
        (change,) = diff["changed"]
        assert change["id"] == items[0]["id"] and diff["unchanged_count"] == 1
        assert "699 元" in change["before"]["summary"]
        assert "799 元" in change["after"]["summary"]
        (ticket,) = store.list_approval_tickets(second.run_id, pending_only=True)
        done = await runner.resolve_approval(ticket.ticket_id, workflow, "approved")
        assert done.status == RunStatus.SUCCEEDED
        assert len(store.list_snapshots(second_inputs["source_uri"])) == 2
        for artifact in store.list_artifacts(second.run_id):
            assert "新增 1 条，变更 1 条" in artifact.content
            assert "799 元" in artifact.content and items[-1]["title"] in artifact.content


@pytest.mark.parametrize("key", ["budget_cny", "timeline_weeks"])
async def test_unviable_proposal_stops_before_approval(key: str) -> None:
    with Storage(":memory:") as storage:
        inputs = {**get_sample_inputs(SOW), key: 1}
        run = await make_runner(storage).start_run(get_builtin_blueprint(SOW), inputs)
        assert run.status == "failed" and "min_score" in run.error
        assert storage.get_step_execution(run.run_id, "pricing_guardrail").status == "failed"
        assert not storage.list_approval_tickets(run.run_id)
        assert not storage.list_artifacts(run.run_id)
