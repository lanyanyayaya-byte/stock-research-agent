from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_port: int = 8000
    database_url: str = f"sqlite+aiosqlite:///{BACKEND_ROOT / 'stock_research.db'}"

    # Three-tier ModelGateway config
    primary_llm_provider: str = "deepseek"
    primary_llm_model: str = "deepseek-flash"
    primary_llm_api_key: str = ""
    primary_llm_base_url: str = "https://api.deepseek.com/v1"

    fast_llm_provider: str = "deepseek"
    fast_llm_model: str = "deepseek-flash"
    fast_llm_api_key: str = ""
    fast_llm_base_url: str = "https://api.deepseek.com/v1"

    fallback_llm_provider: str = "siliconflow"
    fallback_llm_model: str = "Qwen/Qwen3.6-35B-A3B"
    fallback_llm_api_key: str = ""
    fallback_llm_base_url: str = "https://api.siliconflow.cn/v1"

    # Optional external search / financial token
    tavily_api_key: str = ""
    tushare_token: str = ""

    # Workflow safety bounds
    max_reanalysis_retries: int = 2
    default_debate_rounds: int = 2
    react_collector_max_steps: int = 6

    # Resilience & circuit breaker
    tool_timeout_seconds: int = 15
    llm_timeout_seconds: int = 50
    circuit_breaker_fail_threshold: int = 3
    circuit_breaker_recovery_seconds: int = 60

    # Observability
    enable_local_trace_store: bool = True
    langchain_tracing_v2: bool = False
    langchain_endpoint: str = "https://api.smith.langchain.com"
    langchain_api_key: str = ""
    langchain_project: str = "stock-research-agent"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
