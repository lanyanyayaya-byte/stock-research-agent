from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class KlineBar(BaseModel):
    date: str
    open: float
    close: float
    high: float
    low: float
    volume: float
    amount: float = 0.0
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None


class FactSheet(BaseModel):
    """300-word immutable Fact Sheet attached to Supervisor, Sub-Agents, Quality Gate, Debate, and Verdict."""

    symbol: str
    stock_name: str
    market: str = "CN"
    fetched_at: str
    adjustment_mode: str = "qfq (前复权)"
    latest_price: float
    change_pct: float
    open_price: float = 0.0
    high_price: float = 0.0
    low_price: float = 0.0
    prev_close: float = 0.0
    turnover_rate_pct: float | None = None
    volume_ratio: float | None = None
    amplitude_pct: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    total_market_cap_yi: float | None = None
    ma5: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    rsi14: float | None = None
    macd_status: str = ""
    atr14: float | None = None
    support_ref: float | None = None
    resistance_ref: float | None = None
    latest_report_period: str | None = None
    revenue_yoy_pct: float | None = None
    net_profit_yoy_pct: float | None = None
    roe_pct: float | None = None
    main_net_inflow_5d_wan: float | None = None
    missing_fields: list[str] = Field(default_factory=list)

    def to_compact_prompt_block(self) -> str:
        missing_str = "、".join(self.missing_fields) if self.missing_fields else "无（核心维度齐全）"
        pe_str = f"{self.pe_ttm:.2f}" if self.pe_ttm is not None else "MISSING"
        pb_str = f"{self.pb:.2f}" if self.pb is not None else "MISSING"
        mcap_str = f"{self.total_market_cap_yi:.2f}亿" if self.total_market_cap_yi is not None else "MISSING"
        ma20_str = f"{self.ma20:.2f}" if self.ma20 is not None else "MISSING"
        ma60_str = f"{self.ma60:.2f}" if self.ma60 is not None else "MISSING"
        atr_str = f"{self.atr14:.2f}" if self.atr14 is not None else "MISSING"
        sup_str = f"{self.support_ref:.2f}" if self.support_ref is not None else "MISSING"
        res_str = f"{self.resistance_ref:.2f}" if self.resistance_ref is not None else "MISSING"
        rev_str = f"{self.revenue_yoy_pct:+.2f}%" if self.revenue_yoy_pct is not None else "MISSING"
        prof_str = f"{self.net_profit_yoy_pct:+.2f}%" if self.net_profit_yoy_pct is not None else "MISSING"
        flow_str = f"{self.main_net_inflow_5d_wan:+.1f}万" if self.main_net_inflow_5d_wan is not None else "MISSING"

        return (
            f"【不可篡改核心事实底表 · {self.stock_name} ({self.symbol})】\n"
            f"- 采集时间: {self.fetched_at} | 复权口径: {self.adjustment_mode}\n"
            f"- 实时现价: {self.latest_price:.2f} 元 ({self.change_pct:+.2f}%) | 今日区间: {self.low_price:.2f}~{self.high_price:.2f} | 换手率: {self.turnover_rate_pct or 0:.2f}%\n"
            f"- 前复权技术基准: MA20={ma20_str} | MA60={ma60_str} | MACD={self.macd_status or 'N/A'} | RSI14={self.rsi14 or 'N/A'} | ATR14波动={atr_str}\n"
            f"- 客观参考区间: 近期支撑参考={sup_str} | 近期压力参考={res_str}\n"
            f"- 官方估值与财报({self.latest_report_period or '最新期'}): PE-TTM={pe_str} | PB={pb_str} | 总市值={mcap_str} | 营收同比={rev_str} | 净利同比={prof_str}\n"
            f"- 近5日主力净流入: {flow_str}\n"
            f"- 缺失维度声明: {missing_str}（凡标注 MISSING 的字段严禁任何 Agent 估算或编造具体数字！）"
        )


class EvidenceItem(BaseModel):
    evidence_id: str  # e.g. "E01", "E02", "E03", "E04"
    category: str  # "quote_orderbook" | "kline_technical" | "financial_valuation" | "capital_flow" | "news_disclosure"
    title: str
    source: str
    captured_at: str
    status: str = "OK"  # "OK" | "PARTIAL" | "MISSING"
    summary: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    raw_items: list[dict[str, Any]] = Field(default_factory=list)


class EvidenceSnapshot(BaseModel):
    snapshot_id: str
    session_id: str
    symbol: str
    stock_name: str
    created_at: str
    fact_sheet: FactSheet
    evidences: list[EvidenceItem] = Field(default_factory=list)
    kline_series: list[KlineBar] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)

    def get_evidence_map(self) -> dict[str, EvidenceItem]:
        return {item.evidence_id: item for item in self.evidences}
