from __future__ import annotations

import contextvars
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.trace import TraceRecord, TraceSpanRecord

_current_trace_var: contextvars.ContextVar["TraceContext | None"] = contextvars.ContextVar(
    "current_stock_trace_ctx", default=None
)


@dataclass
class SpanData:
    step_order: int
    stage_name: str
    node_name: str
    model_used: str = "internal"
    fallback_from: str | None = None
    status: str = "ok"
    start_offset_ms: float = 0.0
    duration_ms: float = 0.0
    tokens: int = 0
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass
class TraceContext:
    trace_id: str
    session_id: str
    user_query: str
    symbol: str = ""
    horizon: str = "1w"
    started_at: float = field(default_factory=time.perf_counter)
    reanalysis_triggered: bool = False
    has_fallback: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    status: str = "ok"
    spans: list[SpanData] = field(default_factory=list)

    @property
    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.started_at) * 1000, 1)


def start_trace(session_id: str, user_query: str, horizon: str = "1w") -> tuple[TraceContext, contextvars.Token]:
    ctx = TraceContext(
        trace_id=f"tr_{uuid.uuid4().hex[:10]}",
        session_id=session_id,
        user_query=user_query,
        horizon=horizon,
    )
    token = _current_trace_var.set(ctx)
    return ctx, token


def reset_trace(token: contextvars.Token) -> None:
    _current_trace_var.reset(token)


def get_current_trace() -> TraceContext | None:
    return _current_trace_var.get()


@asynccontextmanager
async def trace_span(stage_name: str, node_name: str, model_used: str = "internal"):
    ctx = _current_trace_var.get()
    t0 = time.perf_counter()
    start_offset = round((t0 - ctx.started_at) * 1000, 1) if ctx else 0.0
    span = SpanData(
        step_order=(len(ctx.spans) + 1) if ctx else 1,
        stage_name=stage_name,
        node_name=node_name,
        model_used=model_used,
        start_offset_ms=start_offset,
    )
    if ctx is not None:
        ctx.spans.append(span)
    try:
        yield span
    except Exception as exc:
        if span.status == "ok":
            span.status = "error"
        span.detail["exception"] = exc.__class__.__name__
        span.detail["error_msg"] = str(exc)[:240]
        raise
    finally:
        span.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
        if ctx and span.fallback_from:
            ctx.has_fallback = True
            if span.status == "ok":
                span.status = "fallback"


async def persist_trace(db: AsyncSession, ctx: TraceContext) -> None:
    record = TraceRecord(
        trace_id=ctx.trace_id,
        session_id=ctx.session_id,
        user_query=ctx.user_query[:500],
        symbol=ctx.symbol,
        horizon=ctx.horizon,
        reanalysis_triggered=ctx.reanalysis_triggered,
        has_fallback=ctx.has_fallback,
        total_duration_ms=ctx.elapsed_ms,
        prompt_tokens=ctx.prompt_tokens,
        completion_tokens=ctx.completion_tokens,
        status=ctx.status,
    )
    db.add(record)
    await db.flush()
    for sp in ctx.spans:
        db.add(
            TraceSpanRecord(
                trace_id=ctx.trace_id,
                step_order=sp.step_order,
                stage_name=sp.stage_name,
                node_name=sp.node_name,
                model_used=sp.model_used,
                fallback_from=sp.fallback_from,
                status=sp.status,
                start_offset_ms=sp.start_offset_ms,
                duration_ms=sp.duration_ms,
                tokens=sp.tokens,
                detail_json=sp.detail,
            )
        )
    await db.commit()
