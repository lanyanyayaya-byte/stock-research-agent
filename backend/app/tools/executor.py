from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.core.retry import make_idempotency_key, run_with_retry


@dataclass
class RegisteredTool:
    name: str
    description: str
    args_schema: type[BaseModel]
    handler: Callable[..., Awaitable[dict[str, Any]]]


class ToolExecutor:
    """
    Unified tool execution middleware:
    1. Enforces node-level tool access permissions (only STEP 01 'intent_collector' allowed);
    2. Validates Pydantic input schema and returns structured self-correction hint on invalid args;
    3. Applies timeout + exponential backoff retry;
    4. Deduplicates identical calls within the same session via idempotency cache;
    5. Explicitly marks failed fetches as status='MISSING' to prevent silent LLM hallucination.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self._session_cache: dict[str, dict[str, Any]] = {}

    def clear_session_cache(self, session_id: str) -> None:
        prefix = f"{session_id}:"
        for k in [k for k in self._session_cache if k.startswith(prefix)]:
            self._session_cache.pop(k, None)

    async def execute(
        self,
        *,
        session_id: str,
        caller_node: str,
        tool: RegisteredTool,
        raw_args: dict[str, Any],
    ) -> dict[str, Any]:
        if caller_node != "intent_collector":
            return {
                "status": "DENIED",
                "error": f"节点 '{caller_node}' 被禁止调用外部数据采集工具（仅允许 intent_collector 集中采数）",
            }

        try:
            validated = tool.args_schema.model_validate(raw_args or {})
        except ValidationError as ve:
            return {
                "status": "INVALID_ARGS",
                "error": f"工具 '{tool.name}' 参数校验失败，请修正后重试: {ve.errors()}",
            }

        clean_args = validated.model_dump()
        idem_key = f"{session_id}:{make_idempotency_key(session_id, tool.name, clean_args)}"
        if idem_key in self._session_cache:
            cached = dict(self._session_cache[idem_key])
            cached["cached_hit"] = True
            return cached

        try:
            result = await run_with_retry(
                lambda: tool.handler(**clean_args),
                timeout_seconds=float(self.settings.tool_timeout_seconds),
                max_attempts=2,
                base_delay=0.5,
            )
            if not isinstance(result, dict):
                result = {"status": "OK", "data": result}
            result.setdefault("status", "OK")
        except Exception as exc:
            result = {
                "status": "MISSING",
                "error": f"{exc.__class__.__name__}: {str(exc)[:180]}",
                "anti_hallucination_notice": "该维度数据源暂时不可用，已标记为 MISSING，后续分析严禁编造该项数值。",
            }

        self._session_cache[idem_key] = result
        return result


tool_executor = ToolExecutor()
