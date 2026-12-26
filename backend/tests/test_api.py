"""HTTP contracts exercised against real application lifespans and SQLite."""

import asyncio
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import yaml
from click.testing import CliRunner
from fastapi import FastAPI
from pydantic import ValidationError

from sopforge import __version__
from sopforge.api import create_app
from sopforge.blueprints import get_builtin_blueprint_yaml, get_sample_inputs
from sopforge.cli import cli
from sopforge.config import Settings
from sopforge.domain.errors import (
    BudgetExceededError,
    InvalidStateTransitionError,
    StepExecutionError,
    TemplateRenderError,
)
from sopforge.executors import LLMProvider, LLMResponse

CONTENT = "content-repurposing-sop"
PROPOSAL = "freelance-proposal-sop"
INTEL = "competitor-intel-digest-sop"
CUSTOM = """id: aaa-review
name: 送审
steps:
  - id: review
    name: 审核
    type: approval
    config:
      allow_edit: '{{ inputs.edit }}'
      checklist: '{{ inputs.checks | tojson }}'
"""


@asynccontextmanager
async def _http(app: FastAPI):
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client


@pytest.fixture
def settings(database_path: Path) -> Settings:
    return Settings(db_path=str(database_path), llm_provider="mock", default_budget_usd=5)


@pytest.fixture
async def client(settings):
    async with _http(create_app(settings)) as client:
        yield client


async def _start(client, workflow_id=CONTENT, **inputs):
    response = await client.post(
        "/api/runs", json={"workflow_id": workflow_id, "use_sample": True, "inputs": inputs}
    )
    assert response.status_code == 201, response.text
    detail = response.json()
    assert detail["run"]["status"] == "waiting_approval"
    return detail


async def _resolve(client, detail, decision="approved", **options):
    ticket_id = detail["approvals"][-1]["ticket_id"]
    response = await client.post(
        f"/api/approvals/{ticket_id}/resolve", json={"decision": decision, **options}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_startup_seed_persistence_and_shutdown(settings):
    app = create_app(settings)
    async with _http(app) as client:
        connection = app.state.services.storage.db.connection
        assert (await client.get("/api/health")).json() == {
            "status": "ok",
            "version": __version__,
            "llm_provider": "mock",
            "workflow_count": 3,
            "pending_approvals": 0,
        }
        catalog = (await client.get("/api/blueprints")).json()
        assert [w["id"] for w in catalog] == [INTEL, CONTENT, PROPOSAL]
        for item in catalog:
            assert item["is_builtin"] and item["sample_inputs"] == get_sample_inputs(item["id"])
            assert item["step_count"] == len(item["dag"]["topological_order"])
            detail = (await client.get(f"/api/blueprints/{item['id']}")).json()
            assert detail["raw_yaml"] == get_builtin_blueprint_yaml(item["id"])
            assert detail["dag"] == item["dag"]
            assert detail["spec"]["name"] == item["name"]
        await client.post("/api/blueprints", json={"yaml_content": CUSTOM})
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connection.execute("SELECT 1")
    async with _http(app) as client:
        assert (await client.get("/api/health")).json()["workflow_count"] == 4
        assert (await client.get("/api/blueprints")).json()[-1]["id"] == "aaa-review"


@pytest.mark.parametrize(
    "source",
    [
        "",
        "steps: [",
        "id: missing",
        "steps: []",
        "- value",
        CUSTOM.replace("type: approval", "type: approval\n    depends_on: [review]"),
        CUSTOM.replace("type: approval", "type: approval\n    depends_on: [missing]"),
        CUSTOM + "  - {id: review, name: duplicate, type: approval}",
        CUSTOM + "budget_usd: .inf",
    ],
)
async def test_yaml_diagnostics_and_invalid_save_are_non_mutating(client, source):
    request = {"yaml_content": source}
    response = await client.post("/api/blueprints/validate", json=request)
    assert response.status_code == 200
    body = response.json()
    assert not body["valid"] and body["error"]
    assert body["workflow"] is None and body["dag"] is None
    failed = await client.post("/api/blueprints", json=request)
    assert failed.status_code == 422 and failed.json()["detail"] == body["error"]
    assert len((await client.get("/api/blueprints")).json()) == 3


async def test_blueprint_crud_and_builtin_protection(client):
    url = "/api/blueprints"
    request = {"yaml_content": CUSTOM}
    preview = (await client.post(url + "/validate", json=request)).json()
    assert preview["valid"] and preview["error"] is None
    assert preview["workflow"]["id"] == "aaa-review"
    assert preview["dag"] == {
        "layers": [["review"]],
        "topological_order": ["review"],
        "edges": {"review": []},
    }
    assert (await client.get(url + "/aaa-review")).status_code == 404
    created = await client.post(url, json=request)
    assert created.status_code == 201 and not created.json()["is_builtin"]
    assert created.json()["sample_inputs"] == {}
    assert created.json()["spec"] == preview["workflow"]
    changed = {"yaml_content": CUSTOM.replace("送审", "复审")}
    assert (await client.post(url, json=changed)).status_code == 201
    detail = (await client.get(url + "/aaa-review")).json()
    assert detail["name"] == "复审" and "null" not in detail["raw_yaml"]
    round_trip = await client.post(url + "/validate", json={"yaml_content": detail["raw_yaml"]})
    assert round_trip.json()["workflow"] == detail["spec"]
    deleted = await client.delete(url + "/aaa-review")
    assert deleted.status_code == 204 and deleted.content == b""
    assert (await client.delete(url + "/aaa-review")).status_code == 404
    conflict = await client.post(url, json={"yaml_content": CUSTOM.replace("aaa-review", CONTENT)})
    assert conflict.status_code == 409
    assert (await client.delete(f"{url}/{CONTENT}")).status_code == 400
    assert (await client.get(f"{url}/{CONTENT}")).json()["spec"]["name"] != "送审"


async def test_content_review_edit_export_and_secure_download(client):
    detail = await _start(client, topic="门店预售")
    run = detail["run"]
    run_id = run["run_id"]
    assert detail["inputs"] == {**get_sample_inputs(CONTENT), "topic": "门店预售"}
    assert run["pending_approvals_count"] == 1 and run["artifact_count"] == 0
    assert run["step_counts"]["pending"] == 1 and run["step_counts"]["waiting_approval"] == 1
    assert detail["dag"]["edges"]["human_review"] == ["export_distribution_pack"]
    assert (await client.get("/api/health")).json()["pending_approvals"] == 1
    inbox = (await client.get(f"/api/approvals?status=pending&run_id={run_id}")).json()
    assert inbox == detail["approvals"]
    ticket = inbox[0]
    assert ticket["allow_edit"] and len(ticket["checklist"]) == 3
    assert ticket["workflow_name"] == detail["workflow"]["name"]
    assert ticket["workflow_id"] == CONTENT and ticket["step_name"] == "品牌方审稿"
    url = f"/api/approvals/{ticket['ticket_id']}"
    assert (await client.get(url)).json() == ticket
    revised = {**ticket["payload"], "editor_note": "复核后发布"}
    result = await _resolve(client, detail, comment="同意", edited_payload=revised)
    assert result["run"]["status"] == "succeeded"
    assert result["run"]["reviewer_comment"] == "同意"
    assert result["run"]["step_counts"]["succeeded"] == 8
    assert result["run"]["total_tokens"] == sum(s["tokens_used"] for s in result["steps"]) > 0
    assert result["run"]["total_cost_usd"] == pytest.approx(
        sum(s["cost_usd"] for s in result["steps"])
    )
    assert result["events"][-1]["event_type"] == "run_succeeded"
    assert (await client.get(f"/api/runs/{run_id}")).json() == result
    assert (await client.get("/api/approvals?status=pending")).json() == []
    assert (await client.get("/api/approvals?status=approved")).json() == result["approvals"]
    assert (await client.post(url + "/resolve", json={"decision": "approved"})).status_code == 422
    artifacts = (await client.get(f"/api/runs/{run_id}/artifacts")).json()
    assert (
        artifacts == result["artifacts"] and len(artifacts) == result["run"]["artifact_count"] == 3
    )
    assert {a["mime_type"] for a in artifacts} == {"text/html", "text/markdown", "application/json"}
    for meta in artifacts:
        assert "content" not in meta
        url = f"/api/artifacts/{meta['artifact_id']}"
        artifact = (await client.get(url)).json()
        download = await client.get(url + "/download")
        assert download.content == artifact["content"].encode()
        assert download.headers["content-type"].startswith(meta["mime_type"])
        assert download.headers["content-disposition"] == f'attachment; filename="{meta["name"]}"'
        assert download.headers["x-content-type-options"] == "nosniff"
        if meta["mime_type"] == "text/html":
            assert download.headers["content-security-policy"] == "sandbox"
        elif meta["mime_type"] == "application/json":
            assert download.json() == revised
        else:
            assert "复核后发布" in download.text


async def test_reject_resume_then_approve_without_auto_resume(client):
    detail = await _start(client, PROPOSAL)
    url = f"/api/runs/{detail['run']['run_id']}/resume"
    rejected = await _resolve(client, detail, "rejected", comment="核对周期")
    assert rejected["run"]["status"] == "failed"
    assert rejected["run"]["error"] == "核对周期"
    resumed = (await client.post(url, json={"extra_context": {"revision": 2}})).json()
    assert resumed["run"]["status"] == "waiting_approval"
    assert [a["status"] for a in resumed["approvals"]] == ["rejected", "pending"]
    assert any(e["payload"].get("extra_context") == {"revision": 2} for e in resumed["events"])
    assert (await client.get("/api/approvals?status=rejected")).json() == rejected["approvals"]
    approved = await _resolve(client, resumed, auto_resume=False)
    assert approved["run"]["status"] == "running" and not approved["artifacts"]
    done = (await client.post(url)).json()
    assert done["run"]["status"] == "succeeded" and done["run"]["artifact_count"] == 3
    assert done["run"]["total_cost_usd"] == rejected["run"]["total_cost_usd"]


async def test_readonly_review_uses_resolved_config_and_stays_pending(client):
    await client.post("/api/blueprints", json={"yaml_content": CUSTOM})
    inputs = {"edit": False, "checks": ["日期", "金额"]}
    response = await client.post("/api/runs", json={"workflow_id": "aaa-review", "inputs": inputs})
    ticket = response.json()["approvals"][0]
    assert not ticket["allow_edit"] and ticket["checklist"] == inputs["checks"]
    url = f"/api/approvals/{ticket['ticket_id']}"
    invalid = await client.post(
        url + "/resolve", json={"decision": "approved", "edited_payload": {}}
    )
    assert invalid.status_code == 422 and "不允许编辑" in invalid.json()["detail"]
    assert (await client.get(url)).json() == ticket
    assert (await client.delete("/api/blueprints/aaa-review")).status_code == 409
    assert (await _resolve(client, response.json()))["run"]["status"] == "succeeded"


async def test_updated_blueprint_keeps_past_step_executions(client):
    await client.post("/api/blueprints", json={"yaml_content": CUSTOM})
    started = await client.post(
        "/api/runs", json={"workflow_id": "aaa-review", "inputs": {"edit": True, "checks": []}}
    )
    done = await _resolve(client, started.json())
    new_spec = CUSTOM.replace("id: review", "id: replacement")
    saved = await client.post("/api/blueprints", json={"yaml_content": new_spec})
    assert saved.status_code == 201
    history = (await client.get(f"/api/runs/{done['run']['run_id']}")).json()
    assert history["steps"] == done["steps"]
    assert history["approvals"][0]["step_id"] == "review"


async def test_filters_sorting_and_cancel(client):
    first = await _start(client, INTEL)
    second = await _start(client)
    third = await _start(client, INTEL)
    newest_id = third["run"]["run_id"]
    cancelled = (await client.post(f"/api/runs/{newest_id}/cancel")).json()
    assert cancelled["run"]["status"] == "cancelled"
    assert cancelled["run"]["pending_approvals_count"] == 0
    assert cancelled["approvals"][0]["decision"] == "cancelled"
    assert (await client.get(f"/api/approvals?run_id={newest_id}&status=pending")).json() == []
    inbox = (await client.get("/api/approvals")).json()
    assert inbox == second["approvals"] + first["approvals"] + cancelled["approvals"]
    assert (await client.get("/api/runs?limit=2")).json() == [cancelled["run"], second["run"]]
    query = f"/api/runs?workflow_id={INTEL}&status=waiting_approval&limit=1"
    assert (await client.get(query)).json() == [first["run"]]
    assert (await client.get("/api/runs?limit=0")).status_code == 422
    assert (await client.get("/api/approvals?status=unknown")).status_code == 422
    assert (await client.post("/api/runs", json={"workflow_id": CONTENT})).status_code == 422


class _FixedProvider(LLMProvider):
    async def generate(self, *, prompt, **options):
        return LLMResponse(content={"text": prompt}, tokens_used=16, cost_usd=0.125)


async def test_concurrent_resume_calls_provider_once(settings):
    class CountingProvider(_FixedProvider):
        calls = 0

        async def generate(self, *, prompt, **options):
            self.calls += 1
            return await super().generate(prompt=prompt, **options)

    provider = CountingProvider()
    source = """id: gated
name: Gated
steps:
  - {id: check, name: Review, type: approval}
  - {id: write, name: Generate, type: llm, depends_on: [check]}
"""
    async with _http(create_app(settings, llm_provider=provider)) as client:
        saved = await client.post("/api/blueprints", json={"yaml_content": source})
        assert saved.status_code == 201
        started = await client.post("/api/runs", json={"workflow_id": "gated"})
        approved = await _resolve(client, started.json(), auto_resume=False)
        url = f"/api/runs/{approved['run']['run_id']}"
        responses = await asyncio.gather(client.post(url + "/resume"), client.post(url + "/resume"))
        for response in responses:
            assert response.status_code == 200, response.text
            assert response.json()["run"]["status"] == "succeeded"
        assert provider.calls == 1
        run = (await client.get(url)).json()["run"]
        assert run["status"] == "succeeded"
        assert run["total_cost_usd"] == 0.125
        assert run["total_tokens"] == 16


async def test_blueprint_update_preserves_run_snapshot_and_hours_saved(client):
    source = """id: original
name: Original
estimated_manual_minutes: 90
steps:
  - {id: write, name: Generate, type: llm}
"""
    saved = await client.post("/api/blueprints", json={"yaml_content": source})
    assert saved.status_code == 201
    started = await client.post("/api/runs", json={"workflow_id": "original"})
    done = started.json()
    assert done["run"]["status"] == "succeeded"

    updated = source.replace("Original", "Revised").replace("90", "240")
    updated += "  - {id: check, name: Review, type: approval, depends_on: [write]}\n"
    saved = await client.post("/api/blueprints", json={"yaml_content": updated})
    assert saved.status_code == 201
    assert saved.json()["step_count"] == 2

    [summary] = (await client.get("/api/runs")).json()
    detail = (await client.get(f"/api/runs/{done['run']['run_id']}")).json()
    assert summary == detail["run"] == done["run"]
    assert summary["workflow_name"] == "Original"
    assert summary["step_counts"]["total"] == 1
    assert summary["estimated_manual_minutes"] == 90
    assert detail["workflow"] == done["workflow"]
    assert detail["dag"]["topological_order"] == ["write"]
    report = (await client.get("/api/analytics/overview")).json()
    assert report["estimated_hours_saved"] == 1.5
    assert report["by_workflow"][0]["estimated_hours_saved"] == 1.5


async def test_analytics_exact_costs_outcomes_roi_and_utc_trend(settings):
    app = create_app(settings, llm_provider=_FixedProvider())
    async with _http(app) as client:
        url = "/api/analytics/overview"
        empty = (await client.get(url)).json()
        assert empty["success_rate"] == empty["total_runs"] == empty["total_cost_usd"] == 0
        assert empty["daily_trend"] == empty["by_workflow"] == []
        for name, minutes in [("alpha", 90), ("beta", 120)]:
            source = f"""id: {name}
name: {name}
estimated_manual_minutes: {minutes}
steps:
  - {{id: write, name: generate, type: llm}}
  - {{id: check, name: review, type: approval, depends_on: [write]}}
"""
            assert (
                await client.post("/api/blueprints", json={"yaml_content": source})
            ).status_code == 201
        runs = []
        for workflow_id in ["alpha", "beta", "beta", "alpha", "alpha", "beta"]:
            response = await client.post("/api/runs", json={"workflow_id": workflow_id})
            runs.append(response.json())
        await _resolve(client, runs[0])
        await _resolve(client, runs[1])
        await _resolve(client, runs[2], "rejected")
        await _resolve(client, runs[3], auto_resume=False)
        await client.post(f"/api/runs/{runs[4]['run']['run_id']}/cancel")
        # Pin the two days so midnight during a test cannot change the grouping.
        db = app.state.services.storage.db
        with db.lock, db.connection:
            db.connection.executemany(
                "UPDATE runs SET created_at = ? WHERE run_id = ?",
                [
                    (f"2026-09-0{1 + i // 3}T01:00:00+00:00", r["run"]["run_id"])
                    for i, r in enumerate(runs)
                ],
            )
        report = (await client.get(url)).json()
        workflows = report.pop("by_workflow")
        days = report.pop("daily_trend")
        assert report == {
            "total_runs": 6,
            "succeeded_runs": 2,
            "failed_runs": 1,
            "running_runs": 1,
            "waiting_approval_runs": 1,
            "cancelled_runs": 1,
            "success_rate": 2 / 6,
            "pending_approvals": 1,
            "total_cost_usd": 0.75,
            "total_tokens": 96,
            "estimated_hours_saved": 3.5,
        }
        assert [
            (w["workflow_id"], w["total_runs"], w["estimated_hours_saved"]) for w in workflows
        ] == [("alpha", 3, 1.5), ("beta", 3, 2.0)]
        assert [d["date"] for d in days] == ["2026-09-01", "2026-09-02"]
        assert [d["succeeded_runs"] for d in days] == [2, 0]
        assert [d["estimated_hours_saved"] for d in days] == [3.5, 0]
        assert all(d["total_tokens"] == 48 and d["total_cost_usd"] == 0.375 for d in days)


async def test_untrusted_attachment_name_and_structured_content(settings):
    name = '../..\\目录/文件"\r\nX-Bad: injected.json'
    source = yaml.safe_dump(
        {
            "id": "file",
            "name": "file",
            "steps": [
                {"id": "generate", "type": "llm", "name": "原文", "config": {"artifact_name": name}}
            ],
        }
    )
    async with _http(create_app(settings, llm_provider=_FixedProvider())) as client:
        await client.post("/api/blueprints", json={"yaml_content": source})
        run = (await client.post("/api/runs", json={"workflow_id": "file"})).json()
        meta = run["artifacts"][0]
        response = await client.get(f"/api/artifacts/{meta['artifact_id']}/download")
        assert response.json() == {"text": "原文"}
        disposition = response.headers["content-disposition"]
        assert (
            disposition.startswith('attachment; filename="') and "filename*=UTF-8''" in disposition
        )
        assert not any(c in disposition for c in ["..", "/", "\\", "\n", "\r", ":"])
        assert disposition.count('"') == 2 and "x-bad" not in response.headers
        assert response.headers["x-content-type-options"] == "nosniff"


async def test_missing_resources_return_http_404(client):
    for path in [
        "blueprints/no",
        "runs/no",
        "runs/no/artifacts",
        "artifacts/no",
        "artifacts/no/download",
        "approvals/no",
    ]:
        response = await client.get(f"/api/{path}")
        assert response.status_code == 404 and "not found" in response.json()["detail"]
    for path, body in [
        ("runs", {"workflow_id": "no"}),
        ("runs/no/resume", {}),
        ("runs/no/cancel", {}),
        ("approvals/no/resolve", {"decision": "approved"}),
    ]:
        response = await client.post(f"/api/{path}", json=body)
        assert response.status_code == 404 and "not found" in response.json()["detail"]


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (TemplateRenderError("invalid template"), 422),
        (InvalidStateTransitionError("run", "cancelled", "running"), 409),
        (BudgetExceededError("budget exceeded"), 402),
        (StepExecutionError("executor failed"), 400),
    ],
)
async def test_raised_domain_errors(settings, monkeypatch, error, status):
    async def fail(*args):
        raise error

    app = create_app(settings)
    async with _http(app) as client:
        monkeypatch.setattr(app.state.services.runner, "start_run", fail)
        response = await client.post("/api/runs", json={"workflow_id": CONTENT})
        assert response.status_code == status and response.json() == {"detail": str(error)}


async def test_static_files_spa_and_path_containment(settings, tmp_path):
    root = tmp_path / "dist"
    root.mkdir()
    (root / "index.html").write_text("frontend", encoding="utf-8")
    (root / "app.js").write_text("app()", encoding="utf-8")
    (tmp_path / "private.txt").write_text("private", encoding="utf-8")
    async with _http(create_app(settings, static_dir=root)) as client:
        assert (await client.get("/")).text == "frontend"
        assert (await client.get("/runs/123")).text == "frontend"
        js = await client.get("/app.js")
        assert js.text == "app()" and js.headers["x-content-type-options"] == "nosniff"
        assert (await client.get("/api/health")).json()["status"] == "ok"
        for path in [
            "/api",
            "/api/unknown",
            "/%2e%2e/private.txt",
            "/%2e%2e%5cprivate.txt",
            "/a/%2e%2e%2f%2e%2e/private.txt",
            "/C%3A/private.txt",
            "/%00",
        ]:
            response = await client.get(path)
            assert response.status_code == 404, (path, response.text)
        (root / "index.html").unlink()
        assert (await client.get("/unknown")).status_code == 404


async def test_static_file_and_fallback_reject_outside_symlinks(settings, tmp_path):
    root = tmp_path / "public"
    root.mkdir()
    outside = tmp_path / "outside.html"
    outside.write_text("outside", encoding="utf-8")
    try:
        (root / "index.html").symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"Symlink creation is unavailable: {exc}")
    async with _http(create_app(settings, static_dir=root)) as client:
        assert (await client.get("/index.html")).status_code == 404
        assert (await client.get("/fallback")).status_code == 404


async def test_cors_explicit_origins(monkeypatch):
    monkeypatch.delenv("SOPFORGE_CORS_ORIGINS", raising=False)
    assert Settings().cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]
    monkeypatch.setenv("SOPFORGE_CORS_ORIGINS", " https://one.example, ,https://two.example ")
    settings = Settings(db_path=":memory:")
    assert settings.cors_origins == ["https://one.example", "https://two.example"]
    async with _http(create_app(settings)) as client:
        for origin in [*settings.cors_origins, "https://attacker.example"]:
            res = await client.options(
                "/api/runs",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                },
            )
            if origin in settings.cors_origins:
                assert (
                    res.status_code == 200 and res.headers["access-control-allow-origin"] == origin
                )
            else:
                assert res.status_code == 400 and "access-control-allow-origin" not in res.headers
    monkeypatch.setenv("SOPFORGE_CORS_ORIGINS", "*")
    with pytest.raises(ValidationError, match="explicit origins"):
        Settings()


async def test_serve_passes_settings_and_bind_options_to_uvicorn(monkeypatch, database_path):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **kwargs: calls.append((app, kwargs)))
    result = CliRunner().invoke(
        cli, ["--db", str(database_path), "serve", "--host", "localhost", "--port", "8123"]
    )
    assert result.exit_code == 0, result.output
    [(app, kwargs)] = calls
    assert isinstance(app, FastAPI) and kwargs == {"host": "localhost", "port": 8123}
    assert "/api/health" in app.openapi()["paths"]
    async with _http(app) as client:
        assert (await client.get("/api/health")).status_code == 200
        assert app.state.services.storage.db.path == str(database_path)
