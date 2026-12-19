from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class MonitorOverviewOut(BaseModel):
    gateway: dict[str, Any]
    total_sessions: int
    completed_sessions: int
    reanalysis_rate_pct: float
    fallback_rate_pct: float
    avg_duration_ms: float
