"""Services shared by requests for the lifetime of a single application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request

from sopforge.blueprints import seed_builtin_blueprints
from sopforge.config import Settings
from sopforge.engine import WorkflowRunner
from sopforge.executors import ExecutorRegistry, LLMProvider, create_default_registry
from sopforge.storage import Storage


@dataclass(frozen=True)
class AppServices:
    settings: Settings
    storage: Storage
    registry: ExecutorRegistry
    runner: WorkflowRunner
    builtin_ids: frozenset[str]


def service_lifespan(
    settings: Settings,
    llm_provider: LLMProvider | None,
    http_transport: httpx.AsyncBaseTransport | None,
):
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with Storage(settings.db_path) as storage:
            builtins = seed_builtin_blueprints(storage)
            registry = create_default_registry(storage, settings, llm_provider, http_transport)
            app.state.services = AppServices(
                settings,
                storage,
                registry,
                WorkflowRunner(storage, registry, settings),
                frozenset(workflow.id for workflow in builtins),
            )
            yield

    return lifespan


async def get_services(request: Request) -> AppServices:
    return request.app.state.services


Services = Annotated[AppServices, Depends(get_services)]
