"""Composition root for the built-in executors."""

import httpx

from sopforge.config import Settings
from sopforge.storage import Storage

from .approval import HumanApprovalExecutor
from .collector import CollectorExecutor
from .llm import LLMExecutor, LLMProvider
from .quality_gate import QualityGateExecutor
from .registry import ExecutorRegistry
from .transform import TransformExecutor


def create_default_registry(
    storage: Storage,
    settings: Settings,
    llm_provider: LLMProvider | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> ExecutorRegistry:
    executors = (
        LLMExecutor(settings, llm_provider, http_transport),
        CollectorExecutor(storage, settings, http_transport),
        QualityGateExecutor(),
        HumanApprovalExecutor(),
        TransformExecutor(),
    )
    return ExecutorRegistry({executor.step_type: executor for executor in executors})
