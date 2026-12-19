from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ResearchCreateRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=400, description="研究问题或股票名称/代码")
    horizon: Literal["1w", "1m"] = Field(default="1w", description="研判周期：1w 未来一周，1m 未来一月")
    analysis_focus: Literal["comprehensive", "technical", "fundamental"] = Field(
        default="comprehensive", description="分析深度偏好"
    )
    debate_rounds: int = Field(default=2, ge=1, le=4, description="看涨与看跌 Agent 交互辩论轮次")


class SessionSummaryOut(BaseModel):
    id: str
    query: str
    symbol: str
    stock_name: str
    horizon: str
    analysis_focus: str
    status: str
    current_stage: int
    direction_rating: str | None = None
    confidence: str | None = None
    reanalysis_count: int = 0
    duration_ms: float = 0.0
    created_at: str


class SessionDetailOut(BaseModel):
    session: dict[str, Any]
    snapshot: dict[str, Any] | None = None
    subagent_runs: list[dict[str, Any]] = Field(default_factory=list)
    quality_reviews: list[dict[str, Any]] = Field(default_factory=list)
    debate_rounds: list[dict[str, Any]] = Field(default_factory=list)
    verdict: dict[str, Any] | None = None
    markdown_report: str = ""
