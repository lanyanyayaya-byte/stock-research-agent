from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, TypeVar

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.config import get_settings
from app.core.exceptions import ModelGatewayExhaustedError
from app.core.tracing import get_current_trace

T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMCallMeta:
    model_used: str
    provider: str
    fallback_from: str | None = None
    fallback_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class ModelGateway:
    """Unified tiered LLM gateway with sliding-window circuit breaker and heterogeneous fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.consecutive_failures: int = 0
        self.circuit_open_until: float = 0.0
        self.simulate_primary_failure: bool = False
        self.total_calls: int = 0
        self.fallback_calls: int = 0
        self.last_fallback_reason: str | None = None

    @property
    def is_circuit_open(self) -> bool:
        return self.simulate_primary_failure or (time.time() < self.circuit_open_until)

    def get_health_snapshot(self) -> dict[str, Any]:
        circuit_remaining = max(0, int(self.circuit_open_until - time.time()))
        return {
            "primary_model": f"{self.settings.primary_llm_provider}/{self.settings.primary_llm_model}",
            "fast_model": f"{self.settings.fast_llm_provider}/{self.settings.fast_llm_model}",
            "fallback_model": f"{self.settings.fallback_llm_provider}/{self.settings.fallback_llm_model}",
            "circuit_open": self.is_circuit_open,
            "simulate_primary_failure": self.simulate_primary_failure,
            "circuit_remaining_seconds": circuit_remaining,
            "consecutive_failures": self.consecutive_failures,
            "total_calls": self.total_calls,
            "fallback_calls": self.fallback_calls,
            "last_fallback_reason": self.last_fallback_reason,
        }

    def _build_chat_client(self, tier: str) -> tuple[ChatOpenAI, str, str]:
        s = self.settings
        if tier == "fast":
            return (
                ChatOpenAI(
                    model=s.fast_llm_model,
                    api_key=s.fast_llm_api_key,
                    base_url=s.fast_llm_base_url,
                    temperature=0.1,
                    max_retries=0,
                    timeout=s.llm_timeout_seconds,
                ),
                s.fast_llm_model,
                s.fast_llm_provider,
            )
        if tier == "fallback":
            return (
                ChatOpenAI(
                    model=s.fallback_llm_model,
                    api_key=s.fallback_llm_api_key,
                    base_url=s.fallback_llm_base_url,
                    temperature=0.2,
                    max_retries=1,
                    timeout=s.llm_timeout_seconds + 10,
                ),
                s.fallback_llm_model,
                s.fallback_llm_provider,
            )
        return (
            ChatOpenAI(
                model=s.primary_llm_model,
                api_key=s.primary_llm_api_key,
                base_url=s.primary_llm_base_url,
                temperature=0.2,
                max_retries=0,
                timeout=s.llm_timeout_seconds,
            ),
            s.primary_llm_model,
            s.primary_llm_provider,
        )

    def _record_primary_success(self) -> None:
        self.consecutive_failures = 0

    def _record_primary_failure(self, reason: str) -> None:
        self.consecutive_failures += 1
        self.last_fallback_reason = reason
        if self.consecutive_failures >= self.settings.circuit_breaker_fail_threshold:
            self.circuit_open_until = time.time() + self.settings.circuit_breaker_recovery_seconds

    @staticmethod
    def _extract_tokens(msg: AIMessage) -> tuple[int, int]:
        usage = getattr(msg, "usage_metadata", None) or {}
        if isinstance(usage, dict) and usage:
            return int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
        meta = getattr(msg, "response_metadata", None) or {}
        tu = meta.get("token_usage") or {}
        return int(tu.get("prompt_tokens", 0)), int(tu.get("completion_tokens", 0))

    @staticmethod
    def _accumulate_trace_tokens(pt: int, ct: int) -> None:
        ctx = get_current_trace()
        if ctx is not None:
            ctx.prompt_tokens += pt
            ctx.completion_tokens += ct

    async def ainvoke_messages(
        self,
        messages: list[BaseMessage],
        *,
        tier: str = "primary",
        tools: list[Any] | None = None,
    ) -> tuple[AIMessage, LLMCallMeta]:
        self.total_calls += 1
        t0 = time.perf_counter()
        primary_client, primary_model, primary_provider = self._build_chat_client(tier)

        fallback_from: str | None = None
        fallback_reason: str | None = None

        if not self.is_circuit_open and self.settings.primary_llm_api_key:
            try:
                runnable = primary_client.bind_tools(tools) if tools else primary_client
                resp = await asyncio.wait_for(
                    runnable.ainvoke(messages),
                    timeout=self.settings.llm_timeout_seconds,
                )
                assert isinstance(resp, AIMessage)
                self._record_primary_success()
                pt, ct = self._extract_tokens(resp)
                self._accumulate_trace_tokens(pt, ct)
                return resp, LLMCallMeta(
                    model_used=primary_model,
                    provider=primary_provider,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                fallback_from = primary_model
                fallback_reason = f"{exc.__class__.__name__}: {str(exc)[:140]}"
                self._record_primary_failure(fallback_reason)
        else:
            fallback_from = primary_model
            fallback_reason = (
                "SimulatedPrimaryFailure"
                if self.simulate_primary_failure
                else "CircuitBreakerOpen_or_MissingPrimaryKey"
            )
            self.last_fallback_reason = fallback_reason

        # Tier-2 Heterogeneous Fallback
        if not self.settings.fallback_llm_api_key:
            raise ModelGatewayExhaustedError(f"主模型失败 ({fallback_reason}) 且未配置备用模型 API Key")

        self.fallback_calls += 1
        fb_client, fb_model, fb_provider = self._build_chat_client("fallback")
        try:
            fb_runnable = fb_client.bind_tools(tools) if tools else fb_client
            resp = await asyncio.wait_for(
                fb_runnable.ainvoke(messages),
                timeout=self.settings.llm_timeout_seconds + 12,
            )
            assert isinstance(resp, AIMessage)
            pt, ct = self._extract_tokens(resp)
            self._accumulate_trace_tokens(pt, ct)
            return resp, LLMCallMeta(
                model_used=fb_model,
                provider=fb_provider,
                fallback_from=fallback_from,
                fallback_reason=fallback_reason,
                prompt_tokens=pt,
                completion_tokens=ct,
                duration_ms=round((time.perf_counter() - t0) * 1000, 1),
            )
        except asyncio.CancelledError:
            raise
        except Exception as fb_exc:
            raise ModelGatewayExhaustedError(
                f"主备模型均不可用: primary=({fallback_reason}), fallback=({fb_exc})"
            ) from fb_exc

    async def ainvoke_structured(
        self,
        messages: list[BaseMessage],
        schema_cls: type[T],
        *,
        tier: str = "primary",
    ) -> tuple[T, LLMCallMeta]:
        schema_hint = json.dumps(schema_cls.model_json_schema(), ensure_ascii=False)
        augmented = [
            *messages,
            HumanMessage(
                content=(
                    "请严格仅输出合法的 JSON 对象（不要加 Markdown 解释文字），"
                    f"必须满足以下 JSON Schema：\n{schema_hint}"
                )
            ),
        ]
        msg, meta = await self.ainvoke_messages(augmented, tier=tier)
        parsed = self._parse_json_model(str(msg.content), schema_cls)
        if parsed is not None:
            return parsed, meta

        # Retry once on fallback model if primary returned malformed JSON
        if meta.fallback_from is None and self.settings.fallback_llm_api_key:
            self.fallback_calls += 1
            fb_client, fb_model, fb_provider = self._build_chat_client("fallback")
            t0 = time.perf_counter()
            fb_resp = await fb_client.ainvoke(augmented)
            assert isinstance(fb_resp, AIMessage)
            pt, ct = self._extract_tokens(fb_resp)
            self._accumulate_trace_tokens(pt, ct)
            fb_parsed = self._parse_json_model(str(fb_resp.content), schema_cls)
            if fb_parsed is not None:
                return fb_parsed, LLMCallMeta(
                    model_used=fb_model,
                    provider=fb_provider,
                    fallback_from=meta.model_used,
                    fallback_reason="StructuredJSONParseError",
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 1),
                )

        raise ModelGatewayExhaustedError(f"结构化 JSON 输出解析失败 ({schema_cls.__name__})")

    @staticmethod
    def _parse_json_model(raw: str, schema_cls: type[T]) -> T | None:
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
        candidate = fence.group(1) if fence else cleaned
        if not candidate.startswith("{"):
            brace = re.search(r"\{.*\}", candidate, flags=re.DOTALL)
            if brace:
                candidate = brace.group(0)
        try:
            data = json.loads(candidate)
            return schema_cls.model_validate(data)
        except Exception:
            return None


_gateway: ModelGateway | None = None


def get_model_gateway() -> ModelGateway:
    global _gateway
    if _gateway is None:
        _gateway = ModelGateway()
    return _gateway
