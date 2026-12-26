"""Exercise the installed Click command tree with a persistent local database."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner

from sopforge.blueprints import get_builtin_blueprint_yaml
from sopforge.cli import cli

CONTENT = "content-repurposing-sop"
INTEL = "competitor-intel-digest-sop"
SOW = "freelance-proposal-sop"


@pytest.fixture
def command(database_path: Path):
    runner = CliRunner(
        env={
            "SOPFORGE_LLM_PROVIDER": "mock",
            "SOPFORGE_ALLOW_REMOTE_FETCH": "false",
            "SOPFORGE_DEFAULT_BUDGET_USD": "5",
            "SOPFORGE_OPENAI_API_KEY": None,
            "SOPFORGE_ANTHROPIC_API_KEY": None,
        }
    )

    def invoke(*args: str, exit_code: int = 0, human: bool = False) -> Any:
        options = ["--db", str(database_path)]
        if not human and "--json" not in args:
            options.append("--json")
        result = runner.invoke(cli, [*options, *args])
        assert result.exit_code == exit_code, (result.output, result.exception)
        return result.output if human else json.loads(result.output)

    return invoke


def test_cli_list_validate_review_status_export(command, tmp_path: Path) -> None:
    assert {w["id"] for w in command("list")} == {CONTENT, INTEL, SOW}
    assert "代运营" in command("list", human=True)
    yaml_path = tmp_path / "content.yaml"
    yaml_path.write_text(get_builtin_blueprint_yaml(CONTENT), encoding="utf-8")
    valid = command("validate", str(yaml_path))
    assert valid["valid"] and valid["workflow_id"] == CONTENT
    started = command("run", CONTENT, "--use-sample", "--json")
    assert started["status"] == "waiting_approval"
    run_id = started["run_id"]
    (ticket,) = command("approvals", "--run-id", run_id)
    assert ticket["ticket_id"] == started["pending_approvals"][0]
    assert ticket["step_id"] == "human_review" and ticket["status"] == "pending"
    assert command("resume", run_id)["status"] == "waiting_approval"
    payload = ticket["payload"]
    payload["wechat"]["title"] = "店主确认的烘焙预售指南"
    edited = tmp_path / "review.json"
    edited.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    approved = command(
        "approve", ticket["ticket_id"], "--comment", "同意", "--edit-file", str(edited)
    )
    assert approved["status"] == "succeeded" and approved["reviewer_comment"] == "同意"
    assert command("approvals", run_id) == []
    assert command("approvals", "--all")[0]["status"] == "approved"
    status = command("status", run_id)
    assert status["status"] == "succeeded" and len(status["steps"]) == 8
    folder = tmp_path / "out"
    exported = command("export-artifacts", run_id, "--output-dir", str(folder))
    paths = [Path(p) for p in exported["files"]]
    assert {p.suffix for p in paths} == {".md", ".json", ".html"}
    for path in paths:
        assert path.parent == folder and payload["wechat"]["title"] in path.read_text(
            encoding="utf-8"
        )
    assert "已存在" in command("export-artifacts", run_id, str(folder), exit_code=1)["error"]


def test_yaml_input_file_no_resume_and_manual_resume(command, tmp_path: Path) -> None:
    path = tmp_path / "blueprint.yml"
    path.write_text(get_builtin_blueprint_yaml(SOW), encoding="utf-8")
    overrides = tmp_path / "overrides.yaml"
    overrides.write_text("client_name: 林间订阅服务\n", encoding="utf-8")
    result = command("run", str(path), "--use-sample", "--input-file", str(overrides))
    (ticket,) = command("approvals")
    assert ticket["payload"]["client_name"] == "林间订阅服务"
    approved = command("approve", ticket["ticket_id"], "--no-resume")
    assert approved["status"] == "running" and approved["artifacts"] == []
    assert command("resume", result["run_id"])["status"] == "succeeded"
    assert len(command("status", result["run_id"])["artifacts"]) == 3


def test_reject_with_reason(command) -> None:
    run = command("run", INTEL, "--use-sample")
    result = command("reject", run["pending_approvals"][0], "--comment", "缺少原始凭证")
    assert result["status"] == "failed" and result["error"] == "缺少原始凭证"
    assert command("status", run["run_id"])["artifacts"] == []
    assert command("approvals") == []


def test_invalid_workflow_and_optional_server(
    command, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "sopforge.api", None)
    invalid = tmp_path / "invalid.yaml"
    invalid.write_text(
        "id: cycle\nname: Cycle\nsteps: [{id: a, name: A, type: llm, depends_on: [a]}]",
        encoding="utf-8",
    )
    assert "Cycle" in command("validate", str(invalid), exit_code=1)["error"]
    assert "required input" in command("run", CONTENT, exit_code=1)["error"]
    assert "Web API" in command("serve", exit_code=1, human=True)


def test_rendered_boolean_flags_are_honored(command, tmp_path: Path) -> None:
    path = tmp_path / "gate.yml"
    path.write_text(
        """id: read-only
name: Read only
inputs_schema:
  flag: {type: boolean, default: false}
steps:
  - id: advisory
    name: Advisory
    type: quality_gate
    config:
      target: {}
      rules: {required_fields: [missing]}
      fail_on_error: '{{ inputs.flag }}'
  - id: review
    name: Review
    type: approval
    depends_on: [advisory]
    config:
      review_payload: {title: 未定稿}
      allow_edit: '{{ inputs.flag }}'
""",
        encoding="utf-8",
    )
    run = command("run", str(path))
    (ticket_id,) = run["pending_approvals"]
    edit = tmp_path / "edit.json"
    edit.write_text('{"title":"定稿"}', encoding="utf-8")
    error = command("approve", ticket_id, "--edit-file", str(edit), exit_code=1)
    assert "不允许编辑" in error["error"]
    assert command("approve", ticket_id)["status"] == "succeeded"


def test_serve_passes_static_dir(
    command, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uvicorn

    import sopforge.api as api

    captured: dict[str, object] = {}
    sentinel = object()

    def fake_create_app(settings, *, static_dir=None, **kwargs):
        captured["settings"] = settings
        captured["static_dir"] = static_dir
        return sentinel

    def fake_run(app, *, host, port):
        captured["app"] = app
        captured["host"] = host
        captured["port"] = port

    monkeypatch.setattr(api, "create_app", fake_create_app)
    monkeypatch.setattr(uvicorn, "run", fake_run)
    static_dir = tmp_path / "dist"
    static_dir.mkdir()

    command(
        "serve",
        "--static-dir",
        str(static_dir),
        "--host",
        "0.0.0.0",
        "--port",
        "8123",
        human=True,
    )

    assert captured["app"] is sentinel
    assert captured["static_dir"] == static_dir
    assert captured["host"] == "0.0.0.0"
    assert captured["port"] == 8123


def test_reject_unsafe_output_paths(command, tmp_path: Path) -> None:
    workflow = tmp_path / "unsafe.yml"
    workflow.write_text(
        """id: unsafe
name: Unsafe
steps:
  - id: write
    name: Write
    type: transform
    config: {name: ../outside.json, renderer: json_bundle}
""",
        encoding="utf-8",
    )
    run = command("run", str(workflow))
    error = command("export-artifacts", run["run_id"], str(tmp_path / "out"), exit_code=1)
    assert "文件名" in error["error"] and not (tmp_path / "outside.json").exists()
