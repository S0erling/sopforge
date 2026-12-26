"""Application settings loaded from SOPForge environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator


class Settings(BaseModel):
    """Runtime configuration for the engine."""

    db_path: str = Field(default="sopforge.db")
    llm_provider: str = Field(default="mock")
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str | None = None
    anthropic_api_key: str | None = None
    anthropic_model: str | None = None
    default_budget_usd: float = Field(default=5.0, ge=0)
    allow_remote_fetch: bool = False
    collector_root: Path = Path(".")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    model_config = {"extra": "ignore"}

    @field_validator("cors_origins")
    @classmethod
    def explicit_origins(cls, origins: list[str]) -> list[str]:
        if any("*" in origin for origin in origins):
            raise ValueError("CORS requires explicit origins")
        return origins

    def __init__(self, **values: Any) -> None:
        env_values: dict[str, Any] = {
            "db_path": os.getenv("SOPFORGE_DB_PATH"),
            "llm_provider": os.getenv("SOPFORGE_LLM_PROVIDER"),
            "openai_api_key": os.getenv("SOPFORGE_OPENAI_API_KEY"),
            "openai_base_url": os.getenv("SOPFORGE_OPENAI_BASE_URL"),
            "openai_model": os.getenv("SOPFORGE_OPENAI_MODEL"),
            "anthropic_api_key": os.getenv("SOPFORGE_ANTHROPIC_API_KEY"),
            "anthropic_model": os.getenv("SOPFORGE_ANTHROPIC_MODEL"),
            "default_budget_usd": os.getenv("SOPFORGE_DEFAULT_BUDGET_USD"),
            "allow_remote_fetch": os.getenv("SOPFORGE_ALLOW_REMOTE_FETCH"),
            "collector_root": os.getenv("SOPFORGE_COLLECTOR_ROOT"),
        }
        for key, value in list(env_values.items()):
            if value is None or value == "":
                env_values.pop(key)
        if "allow_remote_fetch" in env_values:
            env_values["allow_remote_fetch"] = env_values["allow_remote_fetch"].lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        if (origins := os.getenv("SOPFORGE_CORS_ORIGINS")) is not None:
            env_values["cors_origins"] = [s.strip() for s in origins.split(",") if s.strip()]
        env_values.update(values)
        super().__init__(**env_values)

    @property
    def database_path(self) -> Path:
        return Path(self.db_path)
