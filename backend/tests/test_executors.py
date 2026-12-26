"""Exercise every built-in executor without permitting a network connection."""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from sopforge.config import Settings
from sopforge.domain.errors import StepExecutionError
from sopforge.domain.models import StepSpec, WorkflowSpec
from sopforge.executors import (
    AnthropicProvider,
    CollectorExecutor,
    DeterministicMockProvider,
    ExecutionContext,
    HumanApprovalExecutor,
    LLMExecutor,
    LLMProvider,
    LLMResponse,
    OpenAICompatibleProvider,
    QualityGateExecutor,
    TransformExecutor,
    create_default_registry,
)
from sopforge.storage import Storage


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: Any, **kwargs: Any) -> None:
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(socket, "getaddrinfo", unexpected)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", unexpected)
    monkeypatch.setenv("SOPFORGE_LLM_PROVIDER", "mock")
    monkeypatch.delenv("SOPFORGE_ALLOW_REMOTE_FETCH", raising=False)
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(f"SOPFORGE_{key}", raising=False)


@pytest.fixture
def storage() -> Iterator[Storage]:
    with Storage(":memory:") as db:
        yield db


def context(step_type: str, **config: Any) -> ExecutionContext:
    step = StepSpec(id="step", type=step_type, name="编审")
    return ExecutionContext(
        run_id="run",
        workflow=WorkflowSpec(id="test", name="业务测试", steps=[step]),
        step=step,
        resolved_config=config,
    )


async def test_registry_and_provider_injection(storage: Storage) -> None:
    registry = create_default_registry(
        storage, Settings(llm_provider="anthropic"), llm_provider=DeterministicMockProvider()
    )
    assert registry.list_types() == ["approval", "collector", "llm", "quality_gate", "transform"]
    result = await registry.get("llm").execute(context("llm", prompt="总结首月续约情况"))
    assert "首月续约" in result.output["summary"]
    assert result.tokens_used > 0 and 0 < result.cost_usd < 0.01


async def test_custom_provider_only_needs_generate(storage: Storage) -> None:
    class EditorialProvider(LLMProvider):
        async def generate(self, *, prompt: str, **options: Any) -> LLMResponse:
            assert options["context_data"]["channel"] == "客服"
            return LLMResponse(content={"summary": prompt}, tokens_used=42, cost_usd=0.002)

    registry = create_default_registry(storage, Settings(), EditorialProvider())
    result = await registry.get("llm").execute(
        context("llm", prompt="复盘投诉", context_data='{"channel":"客服"}')
    )
    assert result.output == {"summary": "复盘投诉"}
    assert (result.tokens_used, result.cost_usd) == (42, 0.002)


async def test_competitor_titles_from_prompt_without_feed() -> None:
    report = await DeterministicMockProvider().generate(
        prompt="行业：影像服务。竞品标题：西桥上线批量洗印。\n竞品标题：东桥调整价格。",
        task_kind="analyze_opportunities",
    )
    assert [item["title"] for item in report.content["opportunities"]] == [
        "西桥上线批量洗印",
        "东桥调整价格",
    ]
    assert "新增 2 条" in report.content["changes"]


async def test_offline_result_depends_on_prompt_and_material() -> None:
    executor = LLMExecutor(Settings())
    ctx = context(
        "llm",
        task_kind="extract_insights",
        prompt="主题：淡季排班\n素材：午间客流下降。晚间增加两人。",
        artifact_name="analysis.json",
    )
    result = await executor.execute(ctx)
    assert await executor.execute(ctx) == result
    assert result.output["topic"] == "淡季排班"
    assert result.output["insights"] == ["午间客流下降", "晚间增加两人"]
    assert result.artifacts[0].content == result.output
    result = await executor.execute(
        context(
            "llm",
            task_kind="qualify_lead",
            prompt="客户：安静书局。项目：库存清点。预算为 3.5 万，周期 6 周。",
        )
    )
    assert result.output["client_name"] == "安静书局"
    assert result.output["budget_cny"] == 35000 and result.output["timeline_weeks"] == 6
    text = await executor.execute(
        context(
            "llm",
            prompt="整理订单",
            task_kind="custom",
            context_data={"topic": "冬季茶饮"},
            response_format="text",
        )
    )
    assert isinstance(text.output, str) and "冬季茶饮" in text.output
    with pytest.raises(StepExecutionError, match="provider"):
        await executor.execute(context("llm", provider="other"))


@pytest.mark.parametrize("base_url", [None, "https://gateway.example/v1/"])
async def test_openai_json_contract(storage: Storage, base_url: str | None) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        base = (base_url or "https://api.openai.com/v1").rstrip("/")
        assert str(request.url) == f"{base}/chat/completions"
        assert request.method == "POST" and request.headers["authorization"] == "Bearer dummy"
        body = json.loads(request.content)
        assert body["response_format"] == {"type": "json_object"}
        assert body["model"] == "test-model" and body["max_tokens"] == 700
        assert body["temperature"] == 0.15
        assert body["messages"][0] == {"role": "system", "content": "只陈述事实"}
        assert "新套餐" in body["messages"][1]["content"]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"title":"价格动态"}'}}],
                "usage": {"prompt_tokens": 21, "completion_tokens": 13, "total_tokens": 34},
            },
        )

    registry = create_default_registry(
        storage,
        Settings(openai_api_key="dummy", openai_base_url=base_url),
        http_transport=httpx.MockTransport(respond),
    )
    result = await registry.get("llm").execute(
        context(
            "llm",
            provider="openai_compatible",
            system_prompt="只陈述事实",
            prompt="写简报",
            context_data='{"title":"新套餐"}',
            model="test-model",
            temperature=0.15,
            max_tokens=700,
            response_format="json",
            artifact_name="report.json",
        )
    )
    assert result.output == {"title": "价格动态"}
    assert result.tokens_used == 34 and result.cost_usd > 0
    assert result.artifacts[0].mime_type == "application/json"


async def test_anthropic_text_contract_and_reported_cost() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert request.headers["x-api-key"] == "dummy"
        assert json.loads(request.content) == {
            "model": "test-sonnet",
            "system": "校对",
            "max_tokens": 150,
            "temperature": 0.3,
            "messages": [{"role": "user", "content": "检查报价"}],
        }
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "核对"}, {"type": "text", "text": "完成"}],
                "usage": {"input_tokens": 24, "output_tokens": 12, "cost_usd": 0.003},
            },
        )

    executor = LLMExecutor(
        Settings(
            llm_provider="anthropic", anthropic_api_key="dummy", anthropic_model="test-sonnet"
        ),
        transport=httpx.MockTransport(respond),
    )
    result = await executor.execute(
        context(
            "llm", prompt="检查报价", system_prompt="校对", response_format="text", max_tokens=150
        )
    )
    assert result.output == "核对完成"
    assert result.tokens_used == 36 and result.cost_usd == 0.003


async def test_anthropic_provider_uses_sonnet_default_model() -> None:
    assert AnthropicProvider(api_key="dummy").model == "claude-sonnet-4-20250514"


@pytest.mark.parametrize("provider", [AnthropicProvider, OpenAICompatibleProvider])
@pytest.mark.parametrize("failure", ["bad_json", "timeout", "http", "missing_key"])
async def test_provider_failures_are_typed(provider: type, failure: str) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("deadline")
        if failure == "http":
            return httpx.Response(429, text="quota exceeded")
        if failure == "missing_key":
            pytest.fail("missing API key must fail before a request")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "broken"}}],
                "content": [{"type": "text", "text": "broken"}],
            },
        )

    client = provider(
        api_key=None if failure == "missing_key" else "dummy",
        transport=httpx.MockTransport(respond),
    )
    with pytest.raises(StepExecutionError) as exc:
        await client.generate(prompt="测试", response_format="json")
    assert "dummy" not in str(exc.value)


@pytest.mark.parametrize("fmt", ["rss", "json"])
async def test_file_snapshots_and_diff(tmp_path: Path, storage: Storage, fmt: str) -> None:
    path = tmp_path / f"feed.{fmt}"
    collector = CollectorExecutor(storage, Settings(collector_root=str(tmp_path)))
    ctx = context("collector", source_type="local_file", path=path.name)

    def write(items: dict[str, str]) -> None:
        if fmt == "json":
            data = json.dumps({"items": [{"id": k, "title": v} for k, v in items.items()]})
        else:
            xml = "".join(
                f"<item><guid>{k}</guid><title>{v}</title></item>" for k, v in items.items()
            )
            data = f"<rss><channel>{xml}</channel></rss>"
        path.write_text(data, encoding="utf-8")

    write({"a": "月费 69 元", "b": "功能升级", "c": "保留项"})
    first = (await collector.execute(ctx)).output
    assert len(first["content_hash"]) == 64 and first["previous_snapshot_id"] is None
    assert first["diff"]["added"] == first["items"]
    assert set(first["items"][0]) == {"id", "title", "summary", "url", "published_at", "source"}
    write({"a": "月费 49 元", "c": "保留项", "d": "开放试用"})
    second = (await collector.execute(ctx)).output
    diff = second["diff"]
    assert second["previous_snapshot_id"] == first["snapshot_id"]
    assert first["content_hash"] != second["content_hash"]
    assert diff["unchanged_count"] == 1
    assert diff["added"] == [second["items"][2]] and diff["removed"] == [first["items"][1]]
    assert diff["changed"] == [
        {"id": "a", "before": first["items"][0], "after": second["items"][0]}
    ]
    third = (await collector.execute(ctx)).output
    assert second["content_hash"] == third["content_hash"] and third["diff"]["unchanged_count"] == 3
    assert storage.get_snapshot(third["snapshot_id"]).content == third["items"]


@pytest.mark.parametrize(
    ("name", "text", "title"),
    [
        (
            "source.xml",
            '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>上新</title>'
            '<link href="https://brand.example/post"/><updated>2026</updated></entry></feed>',
            "上新",
        ),
        ("source.md", "# 会员调价\n说明\n\n## 库存更新\n详情", "会员调价"),
        ("source.txt", "门店周报\n排班计划", "门店周报"),
    ],
)
async def test_atom_markdown_text(
    tmp_path: Path, storage: Storage, name: str, text: str, title: str
) -> None:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    collector = CollectorExecutor(storage, Settings(collector_root=str(tmp_path)))
    result = await collector.execute(context("collector", source_type="local_file", path=str(path)))
    item = result.output["items"][0]
    assert item["title"] == title
    if name.endswith(".xml"):
        assert item["url"] == "https://brand.example/post" and item["published_at"] == "2026"


async def test_block_traversal_and_xml_entities(tmp_path: Path, storage: Storage) -> None:
    root = tmp_path / "safe"
    root.mkdir()
    outside = tmp_path / "data.txt"
    outside.write_text("private", encoding="utf-8")
    collector = CollectorExecutor(storage, Settings(collector_root=str(root)))
    for path in ("../data.txt", "..\\data.txt", str(outside), r"\\server\share\data"):
        with pytest.raises(StepExecutionError):
            await collector.execute(context("collector", source_type="local_file", path=path))
    for dtd in ["<!DOCTYPE rss>", '<!DOCTYPE rss [<!ENTITY secret SYSTEM "file:///secret">]>']:
        (root / "unsafe.xml").write_text(dtd + "<rss/>", encoding="utf-8")
        with pytest.raises(StepExecutionError, match="DTD"):
            await collector.execute(
                context("collector", source_type="local_file", path="unsafe.xml")
            )
    assert not storage.list_snapshots()


@pytest.mark.parametrize(
    "url",
    [
        "file:///data",
        "ftp://8.8.8.8/feed",
        "http://localhost/",
        "http://127.0.0.1/",
        "http://10.1.2.3/",
        "http://169.254.169.254/latest",
        "http://169.254.2.3/",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://240.0.0.5/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "https://[fe80::1]/",
        "https://user:pass@8.8.8.8/",
    ],
)
async def test_ssrf_address_filters(storage: Storage, url: str) -> None:
    transport = httpx.MockTransport(lambda _: pytest.fail("blocked address reached transport"))
    collector = CollectorExecutor(storage, Settings(allow_remote_fetch=True), transport)
    with pytest.raises(StepExecutionError):
        await collector.execute(context("collector", source_type="http_feed", url=url))
    assert not storage.list_snapshots()


async def test_remote_off_by_default_and_dns_pinning(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = context("collector", source_type="http_feed", url="https://news.example:8443/feed")
    with pytest.raises(StepExecutionError, match="disabled"):
        await CollectorExecutor(storage, Settings()).execute(ctx)
    addresses = ["8.8.8.8", "192.168.1.1"]
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 8443)) for address in addresses
        ],
    )
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.host == "8.8.8.8" and request.url.port == 8443
        assert request.headers["host"] == "news.example:8443"
        assert request.extensions["sni_hostname"] == "news.example"
        assert 0 < request.extensions["timeout"]["read"] <= 10
        return httpx.Response(200, json=[{"title": "新品上线"}])

    collector = CollectorExecutor(
        storage, Settings(allow_remote_fetch=True), httpx.MockTransport(respond)
    )
    with pytest.raises(StepExecutionError, match="SSRF"):
        await collector.execute(ctx)
    assert not calls
    addresses.pop()
    result = await collector.execute(ctx)
    assert len(calls) == 1 and result.output["items"][0]["title"] == "新品上线"


@pytest.mark.parametrize("failure", ["redirect", "size", "stream", "timeout"])
async def test_redirect_limit_and_timeout(storage: Storage, failure: str) -> None:
    class LargeStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 2**21
            yield b"y"

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "8.8.8.8"
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "http://localhost/"})
        if failure == "size":
            return httpx.Response(200, headers={"Content-Length": str(2**21 + 1)})
        if failure == "stream":
            return httpx.Response(200, stream=LargeStream())
        raise httpx.ConnectTimeout("deadline")

    executor = CollectorExecutor(
        storage, Settings(allow_remote_fetch=True), httpx.MockTransport(respond)
    )
    with pytest.raises(StepExecutionError):
        await executor.execute(
            context("collector", source_type="http_feed", url="https://8.8.8.8/")
        )
    assert not storage.list_snapshots()


async def test_quality_gate_reports_every_failure_and_can_be_advisory() -> None:
    ctx = context(
        "quality_gate",
        target='{"copy":"保证暴富"}',
        rules={"required_fields": ["title"], "forbidden_phrases": ["暴富"]},
    )
    with pytest.raises(StepExecutionError, match="required_fields.*title.*forbidden_phrases.*暴富"):
        await QualityGateExecutor().execute(ctx)
    ctx.resolved_config["fail_on_error"] = False
    result = await QualityGateExecutor().execute(ctx)
    assert not result.output["passed"] and len(result.output["failures"]) == 2
    ctx.resolved_config["target"] = {"title": "周报"}
    assert (await QualityGateExecutor().execute(ctx)).output["score"] == 1


async def test_ticket_holds_business_payload() -> None:
    result = await HumanApprovalExecutor().execute(
        context(
            "approval",
            review_payload='{"amount":1200}',
            prompt="确认报价",
            checklist=["含税"],
            allow_edit=False,
        )
    )
    assert result.pause_for_approval and "含税" in result.approval_prompt
    assert "不允许编辑" in result.approval_prompt
    assert result.approval_payload == result.output == {"amount": 1200}


@pytest.mark.parametrize("html", ["html_share_card", "html_intel_digest", "html_sow_proposal"])
async def test_transform_autoescape_multiple_formats(html: str) -> None:
    attack = '<script>alert("x")</script><img onerror=alert(1)>'
    data = {"title": attack, "summary": "{{ 7 * 9 }}", "content": attack}
    result = await TransformExecutor().execute(
        context(
            "transform",
            data=data,
            outputs=[
                {"renderer": html, "name": "preview.html"},
                {
                    "renderer": "jinja_markdown",
                    "name": "content.md",
                    "template": "# {{ data.title }}",
                },
                {"renderer": "json_bundle", "name": "bundle.json"},
            ],
        )
    )
    preview, markdown, bundle = result.artifacts
    assert "&lt;script&gt;" in preview.content and "<script>" not in preview.content
    assert "<img" not in preview.content and "{{ 7 * 9 }}" in preview.content
    assert markdown.content == f"# {attack}" and json.loads(bundle.content) == data
    assert len(result.output["artifacts"]) == 3 and result.output["summary"] == markdown.content


async def test_sandbox_disallows_private_attributes() -> None:
    with pytest.raises(StepExecutionError, match="unsafe"):
        await TransformExecutor().execute(
            context(
                "transform",
                name="readme.md",
                renderer="jinja_markdown",
                template="{{ data.__class__ }}",
            )
        )
