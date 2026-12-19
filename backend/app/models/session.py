from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResearchSession(Base):
    __tablename__ = "research_sessions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    query: Mapped[str] = mapped_column(String(500), nullable=False)
    symbol: Mapped[str] = mapped_column(String(24), default="", index=True)
    stock_name: Mapped[str] = mapped_column(String(64), default="")
    market: Mapped[str] = mapped_column(String(16), default="CN")
    horizon: Mapped[str] = mapped_column(String(16), default="1w")
    analysis_focus: Mapped[str] = mapped_column(String(32), default="comprehensive")
    debate_rounds: Mapped[int] = mapped_column(Integer, default=2)
    reanalysis_count: Mapped[int] = mapped_column(Integer, default=0)
    selected_agents_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="running", index=True)
    current_stage: Mapped[int] = mapped_column(Integer, default=0)
    direction_rating: Mapped[str | None] = mapped_column(String(32), nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(24), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvidenceSnapshotRecord(Base):
    __tablename__ = "evidence_snapshots"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    fact_sheet_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidences_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    kline_series_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    missing_fields_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
