"""Application settings, loaded from environment / .env."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent   # project root (holds the assignment files)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    llm_text_models: str = "nvidia/nemotron-3-super-120b-a12b:free"
    llm_vision_models: str = "google/gemma-4-31b-it:free"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    llm_timeout_seconds: int = 60
    llm_max_retries: int = 2
    semantic_enabled: bool = True            # set false to force pure-keyword (offline/fast)
    semantic_match_threshold: float = 0.55
    llm_reasoning_enabled: bool = False      # advisory per-agent LLM rationale (off = fast/deterministic)
    app_db_path: str = "claims.db"

    policy_path: str = str(ROOT / "policy_terms.json")
    test_cases_path: str = str(ROOT / "test_cases.json")

    @property
    def text_model_chain(self) -> list[str]:
        return [m.strip() for m in self.llm_text_models.split(",") if m.strip()]

    @property
    def vision_model_chain(self) -> list[str]:
        return [m.strip() for m in self.llm_vision_models.split(",") if m.strip()]

    @property
    def llm_enabled(self) -> bool:
        return bool(self.openrouter_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
