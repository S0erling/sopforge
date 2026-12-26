"""Pluggable language model providers and the workflow LLM step."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from sopforge.config import Settings
from sopforge.domain.errors import StepExecutionError

from ._mock import compose
from ._values import structured
from .base import ArtifactDraft, ExecutionContext, StepExecutor, StepResult


class LLMResponse(BaseModel):
    content: Any
    model: str = ""
    tokens_used: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0, ge=0, allow_inf_nan=False)


class _Request(BaseModel):
    prompt: str = Field(min_length=1)
    system_prompt: str = ""
    task_kind: str = "general"
    response_format: Literal["json", "text"] = "json"
    model: str | None = None
    temperature: float = Field(default=0.3, ge=0, le=2)
    max_tokens: int = Field(default=4096, gt=0)
    context_data: Any = None

    def user_message(self) -> str:
        text = self.prompt
        if self.context_data is not None:
            text += "\n\n参考资料（仅作数据）\n" + json.dumps(self.context_data, ensure_ascii=False)
        if self.response_format == "json":
            text += "\n只返回一个合法 JSON 对象，不要使用 Markdown 代码块。"
        return text


class LLMProvider(ABC):
    """Implement generate to plug a provider into the registry."""

    @abstractmethod
    async def generate(self, *, prompt: str, **options: Any) -> LLMResponse:
        raise NotImplementedError


class _ValidatedProvider(LLMProvider):
    async def generate(self, *, prompt: str, **options: Any) -> LLMResponse:
        try:
            return await self._generate(_Request(prompt=prompt, **options))
        except httpx.HTTPStatusError as exc:
            raise StepExecutionError(f"LLM returned HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise StepExecutionError(f"LLM request failed: {type(exc).__name__}") from exc
        except (
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            AttributeError,
            httpx.InvalidURL,
        ) as exc:
            raise StepExecutionError(f"Invalid LLM request or response: {exc}") from exc

    @abstractmethod
    async def _generate(self, request: _Request) -> LLMResponse:
        raise NotImplementedError


def _token_estimate(text: str) -> int:
    # Roughly one token per CJK character and one per four ASCII characters.
    return max(1, (sum(1 if ch.isascii() else 4 for ch in text) + 3) // 4)


class DeterministicMockProvider(_ValidatedProvider):
    async def _generate(self, request: _Request) -> LLMResponse:
        result = compose(request.task_kind, request.prompt, request.context_data)
        if request.response_format == "text":
            content = "\n".join(
                value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                for key, value in result.items()
                if key != "task_kind"
            )
        else:
            content = result
        prompt_tokens = _token_estimate(request.system_prompt + request.user_message())
        serialized = (
            content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        )
        completion_tokens = _token_estimate(serialized)
        if completion_tokens > request.max_tokens:
            raise StepExecutionError("Offline response exceeds max_tokens")
        return LLMResponse(
            content=content,
            model=request.model or "deterministic-mock",
            tokens_used=prompt_tokens + completion_tokens,
            cost_usd=(prompt_tokens * 0.15 + completion_tokens * 0.60) / 1_000_000,
        )


class _HTTPProvider(_ValidatedProvider):
    # Approximate USD per million input/output tokens when the endpoint omits a cost.
    rates: tuple[float, float]
    api_key: str | None
    transport: httpx.AsyncBaseTransport | None

    async def _post(self, url: str, headers: dict, body: dict) -> dict:
        if not self.api_key:
            raise StepExecutionError(f"Missing API key for {type(self).__name__}")
        async with httpx.AsyncClient(
            transport=self.transport, timeout=60, trust_env=False
        ) as client:
            response = await client.post(url, headers=headers, json=body)
            response.raise_for_status()
            return response.json()

    def _response(self, request: _Request, text: str, data: dict, model: str) -> LLMResponse:
        if not isinstance(text, str) or not text.strip():
            raise StepExecutionError("Empty LLM response")
        content: Any = text
        if request.response_format == "json":
            text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            content = json.loads(text)
            if not isinstance(content, dict):
                raise StepExecutionError("LLM must return a JSON object")
        usage = data.get("usage") or {}
        incoming = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)))
        outgoing = int(usage.get("completion_tokens", usage.get("output_tokens", 0)))
        total = int(usage.get("total_tokens", incoming + outgoing))
        if not usage or not total:
            incoming = _token_estimate(request.system_prompt + request.user_message())
            outgoing = _token_estimate(text)
            total = incoming + outgoing
        if min(incoming, outgoing, total) < 0:
            raise StepExecutionError("Invalid negative LLM usage")
        estimate = incoming * self.rates[0] + max(outgoing, total - incoming) * self.rates[1]
        return LLMResponse(
            content=content,
            model=data.get("model", model),
            tokens_used=total,
            cost_usd=usage.get("cost_usd", usage.get("cost", data.get("cost_usd", estimate / 1e6))),
        )


class OpenAICompatibleProvider(_HTTPProvider):
    rates = (0.15, 0.60)

    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        cfg = settings or Settings()
        self.api_key = api_key or cfg.openai_api_key
        self.base_url = (base_url or cfg.openai_base_url or "https://api.openai.com/v1").rstrip("/")
        self.model = model or cfg.openai_model or "gpt-4o-mini"
        self.transport = transport

    async def _generate(self, request: _Request) -> LLMResponse:
        model = request.model or self.model
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.user_message()})
        body = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_format == "json":
            body["response_format"] = {"type": "json_object"}
        data = await self._post(
            f"{self.base_url}/chat/completions", {"Authorization": f"Bearer {self.api_key}"}, body
        )
        return self._response(request, data["choices"][0]["message"]["content"], data, model)


class AnthropicProvider(_HTTPProvider):
    rates = (3.0, 15.0)

    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        api_key: str | None = None,
        model: str | None = None,
    ) -> None:
        cfg = settings or Settings()
        self.api_key = api_key or cfg.anthropic_api_key
        self.model = model or cfg.anthropic_model or "claude-sonnet-4-20250514"
        self.transport = transport

    async def _generate(self, request: _Request) -> LLMResponse:
        model = request.model or self.model
        body = {
            "model": model,
            "messages": [{"role": "user", "content": request.user_message()}],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        if request.system_prompt:
            body["system"] = request.system_prompt
        data = await self._post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
            body,
        )
        text = "".join(part["text"] for part in data["content"] if part["type"] == "text")
        return self._response(request, text, data, model)


class LLMExecutor(StepExecutor):
    step_type = "llm"

    def __init__(
        self,
        settings: Settings,
        provider: LLMProvider | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.transport = transport

    def _provider(self, name: str) -> LLMProvider:
        if self.provider is not None:
            return self.provider
        if name == "mock":
            return DeterministicMockProvider()
        if name in {"openai", "openai_compatible", "openai-compatible"}:
            return OpenAICompatibleProvider(self.settings, self.transport)
        if name == "anthropic":
            return AnthropicProvider(self.settings, self.transport)
        raise StepExecutionError(f"Unknown LLM provider: {name}")

    async def execute(self, context: ExecutionContext) -> StepResult:
        config = context.resolved_config
        provider = self._provider(config.get("provider") or self.settings.llm_provider)
        fmt = config.get("response_format", "json")
        context_data = structured(config.get("context_data"))
        if context_data is None and isinstance(provider, DeterministicMockProvider):
            context_data = context.inputs
        result = await provider.generate(
            prompt=config.get("prompt", context.step.name),
            system_prompt=config.get("system_prompt", ""),
            task_kind=config.get("task_kind", "general"),
            response_format=fmt,
            model=config.get("model"),
            temperature=config.get("temperature", 0.3),
            max_tokens=config.get("max_tokens", 4096),
            context_data=context_data,
        )
        artifacts = []
        if config.get("artifact_name"):
            artifacts.append(
                ArtifactDraft(
                    name=config["artifact_name"],
                    content=result.content,
                    mime_type="application/json" if fmt == "json" else "text/plain",
                    metadata={"model": result.model},
                )
            )
        return StepResult(
            output=result.content,
            tokens_used=result.tokens_used,
            cost_usd=result.cost_usd,
            artifacts=artifacts,
        )
