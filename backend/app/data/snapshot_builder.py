from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.data.symbol_resolver import ResolvedSymbol
from app.schemas.evidence import EvidenceItem, EvidenceSnapshot, FactSheet, KlineBar


def build_evidence_snapshot(
    *,
    session_id: str,
    sym: ResolvedSymbol,
    quote: dict[str, Any],
    tech: dict[str, Any],
    kline_source: str,
    fundamental: dict[str, Any],
    capital: dict[str, Any],
    news_disc: dict[str, Any],
) -> EvidenceSnapshot:
    """Freeze all collected market, qfq technical, financial, capital, and announcement data into an immutable EvidenceSnapshot."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    snap_id = f"SNAP-{uuid.uuid4().hex[:8].upper()}"
    missing_fields: list[str] = []

    evidences: list[EvidenceItem] = []
    t_metrics = tech.get("metrics", {}) if tech.get("status") == "OK" else {}
    bars: list[KlineBar] = tech.get("bars", []) if tech.get("status") == "OK" else []

    # E01: Real-time Quote & 5-Level Orderbook
    if quote.get("status") == "OK":
        ob = quote.get("orderbook", {})
        evidences.append(
            EvidenceItem(
                evidence_id="E01",
                category="quote_orderbook",
                title="实时行情快照与五档买卖盘口",
                source=quote.get("source", "Level-1 实时盘口"),
                captured_at=quote.get("quote_time", now_str),
                status="OK",
                summary=(
                    f"现价 {quote['latest_price']:.2f} 元 ({quote['change_pct']:+.2f}%)，今日区间 {quote['low_price']:.2f}~{quote['high_price']:.2f} 元，"
                    f"换手率 {quote.get('turnover_rate_pct') or 0:.2f}%，量比 {quote.get('volume_ratio') or 0:.2f}；"
                    f"五档总买盘 {ob.get('total_bid_hands', 0)} 手 vs 总卖盘 {ob.get('total_ask_hands', 0)} 手（盘口委比 {ob.get('order_imbalance_pct', 0):+.2f}%）。"
                ),
                metrics={
                    "latest_price": quote["latest_price"],
                    "change_pct": quote["change_pct"],
                    "turnover_rate_pct": quote.get("turnover_rate_pct"),
                    "volume_ratio": quote.get("volume_ratio"),
                    "amplitude_pct": quote.get("amplitude_pct"),
                    "order_imbalance_pct": ob.get("order_imbalance_pct"),
                },
                raw_items=ob.get("asks", [])[::-1] + ob.get("bids", []),
            )
        )
    else:
        missing_fields.append("实时五档盘口(E01)")

    # E02: Forward-adjusted (qfq) K-line & Deterministic Technical Indicators
    if tech.get("status") == "OK" and t_metrics:
        evidences.append(
            EvidenceItem(
                evidence_id="E02",
                category="kline_technical",
                title="前复权(qfq)价格趋势与确定性技术指标",
                source=f"{kline_source} + 本地向量化指标引擎",
                captured_at=now_str,
                status="OK",
                summary=(
                    f"{t_metrics['trend_alignment']}；近5日涨跌 {t_metrics['return_5d_pct']:+.2f}%，近20日涨跌 {t_metrics['return_20d_pct']:+.2f}%；"
                    f"MA5={t_metrics['ma5']} / MA20={t_metrics['ma20']} / MA60={t_metrics['ma60']}；"
                    f"{t_metrics['macd_status']}；RSI(14)={t_metrics['rsi14']}，KDJ=({t_metrics['kdj_k']},{t_metrics['kdj_d']},{t_metrics['kdj_j']})；"
                    f"ATR(14)波动={t_metrics['atr14']} 元，近5日量能较20日均量 {t_metrics['vol_5d_vs_20d_pct']:+.1f}%。"
                ),
                metrics=t_metrics,
                raw_items=[b.model_dump() for b in bars[-10:]],
            )
        )
    else:
        missing_fields.append("前复权K线与技术指标(E02)")

    # E03: Standardized Financial Statements & Official Valuation
    if fundamental.get("status") in ("OK", "PARTIAL"):
        rep_p = fundamental.get("report_period", "最新报告期")
        pe = fundamental.get("pe_ttm")
        pb = fundamental.get("pb")
        rev_yoy = fundamental.get("revenue_yoy_pct")
        np_yoy = fundamental.get("net_profit_yoy_pct")
        roe = fundamental.get("roe_pct")
        evidences.append(
            EvidenceItem(
                evidence_id="E03",
                category="financial_valuation",
                title="官方估值口径与定期财务报表核心指标",
                source=fundamental.get("source", "交易所财报与官方估值"),
                captured_at=now_str,
                status=fundamental.get("status", "OK"),
                summary=(
                    f"官方滚动市盈率 PE-TTM={pe if pe is not None else 'N/A'}，市净率 PB={pb if pb is not None else 'N/A'}，"
                    f"总市值 {fundamental.get('total_market_cap_yi') or 'N/A'} 亿元；"
                    f"报告期 {rep_p}：营收 {fundamental.get('revenue_yi') or 'N/A'} 亿元 (同比 {f'{rev_yoy:+.2f}%' if rev_yoy is not None else 'N/A'})，"
                    f"归母净利 {fundamental.get('net_profit_yi') or 'N/A'} 亿元 (同比 {f'{np_yoy:+.2f}%' if np_yoy is not None else 'N/A'})，"
                    f"ROE={roe if roe is not None else 'N/A'}%，毛利率={fundamental.get('gross_margin_pct') or 'N/A'}%，"
                    f"经营现金流净额={fundamental.get('operating_cashflow_yi') or 'N/A'} 亿元，资产负债率={fundamental.get('debt_to_asset_pct') or 'N/A'}%。"
                ),
                metrics={k: v for k, v in fundamental.items() if k not in ("status", "source")},
            )
        )
    else:
        missing_fields.append("财务报表与估值(E03)")

    # E04: Main Force Capital Flow & Chip Dynamics
    if capital.get("status") == "OK":
        evidences.append(
            EvidenceItem(
                evidence_id="E04",
                category="capital_flow",
                title="主力与超大单资金流向明细",
                source=capital.get("source", "东方财富资金流"),
                captured_at=capital.get("latest_date", now_str),
                status="OK",
                summary=(
                    f"最新交易日主力净流入 {capital['main_net_1d_wan']:+.1f} 万元（净占比 {capital['main_net_1d_ratio_pct']:+.2f}%）；"
                    f"近5日主力累计净流入 {capital['main_net_5d_wan']:+.1f} 万元（5日内有 {capital['inflow_days_in_last_5']} 日净流入，超大单5日累计 {capital['super_large_5d_wan']:+.1f} 万元）；"
                    f"近20日主力累计净流入 {capital['main_net_20d_wan']:+.1f} 万元。"
                ),
                metrics={k: v for k, v in capital.items() if k not in ("status", "source", "recent_5d_breakdown")},
                raw_items=capital.get("recent_5d_breakdown", []),
            )
        )
    else:
        missing_fields.append("主力资金流向(E04)")

    # E05: Official Disclosures, Stock News & CLS Telegraphs
    if news_disc.get("status") == "OK":
        items = news_disc.get("items", [])
        headlines = "；".join([f"[{it['type']} {it['time']}] {it['title']}" for it in items[:5]])
        evidences.append(
            EvidenceItem(
                evidence_id="E05",
                category="news_disclosure",
                title="上市公司法定公告、个股资讯与财联社电报",
                source=news_disc.get("source", "法定公告与正规财经源"),
                captured_at=now_str,
                status="OK",
                summary=(
                    f"共采集法定公告 {news_disc.get('official_notices_count', 0)} 条、正规个股资讯 {news_disc.get('news_count', 0)} 条、"
                    f"财联社市场电报 {news_disc.get('cls_count', 0)} 条。重点摘要：{headlines}"
                ),
                metrics={
                    "official_notices_count": news_disc.get("official_notices_count", 0),
                    "news_count": news_disc.get("news_count", 0),
                    "cls_count": news_disc.get("cls_count", 0),
                },
                raw_items=items,
            )
        )
    else:
        missing_fields.append("公告与新闻快讯(E05)")

    latest_price = (
        float(quote["latest_price"])
        if quote.get("status") == "OK"
        else float(t_metrics.get("latest_close_qfq", 0.0))
    )
    change_pct = float(quote.get("change_pct", 0.0)) if quote.get("status") == "OK" else 0.0

    fact_sheet = FactSheet(
        symbol=sym.full_symbol,
        stock_name=sym.name,
        market=sym.market_label,
        fetched_at=quote.get("quote_time", now_str) if quote.get("status") == "OK" else now_str,
        latest_price=latest_price,
        change_pct=change_pct,
        open_price=float(quote.get("open_price", latest_price)),
        high_price=float(quote.get("high_price", latest_price)),
        low_price=float(quote.get("low_price", latest_price)),
        prev_close=float(quote.get("prev_close", latest_price)),
        turnover_rate_pct=quote.get("turnover_rate_pct"),
        volume_ratio=quote.get("volume_ratio"),
        amplitude_pct=quote.get("amplitude_pct"),
        pe_ttm=fundamental.get("pe_ttm") if fundamental else quote.get("pe_ttm"),
        pb=fundamental.get("pb") if fundamental else quote.get("pb"),
        total_market_cap_yi=fundamental.get("total_market_cap_yi") if fundamental else quote.get("total_market_cap_yi"),
        ma5=t_metrics.get("ma5"),
        ma20=t_metrics.get("ma20"),
        ma60=t_metrics.get("ma60"),
        rsi14=t_metrics.get("rsi14"),
        macd_status=t_metrics.get("macd_status", ""),
        atr14=t_metrics.get("atr14"),
        support_ref=t_metrics.get("support_ref"),
        resistance_ref=t_metrics.get("resistance_ref"),
        latest_report_period=fundamental.get("report_period"),
        revenue_yoy_pct=fundamental.get("revenue_yoy_pct"),
        net_profit_yoy_pct=fundamental.get("net_profit_yoy_pct"),
        roe_pct=fundamental.get("roe_pct"),
        main_net_inflow_5d_wan=capital.get("main_net_5d_wan") if capital.get("status") == "OK" else None,
        missing_fields=missing_fields,
    )

    return EvidenceSnapshot(
        snapshot_id=snap_id,
        session_id=session_id,
        symbol=sym.full_symbol,
        stock_name=sym.name,
        created_at=now_str,
        fact_sheet=fact_sheet,
        evidences=evidences,
        kline_series=bars,
        missing_fields=missing_fields,
    )
