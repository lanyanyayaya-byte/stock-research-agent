from __future__ import annotations

import asyncio

from app.data.capital_news_provider import fetch_capital_flow, fetch_disclosures_and_news
from app.data.fundamental_provider import fetch_fundamental_and_valuation
from app.data.indicators import compute_technical_indicators
from app.data.market_provider import fetch_qfq_klines, fetch_realtime_quote
from app.data.snapshot_builder import build_evidence_snapshot
from app.data.symbol_resolver import resolve_stock_symbol


async def main(query: str = "北方华创") -> None:
    sym = await resolve_stock_symbol(query)
    print(f"[1] 标的消歧成功: {sym.name} ({sym.full_symbol}) - {sym.market_label}")

    quote = await fetch_realtime_quote(sym)
    df, k_src = await fetch_qfq_klines(sym, quote=quote)
    tech = compute_technical_indicators(df)
    fin, cap, news = await asyncio.gather(
        fetch_fundamental_and_valuation(sym, quote=quote),
        fetch_capital_flow(sym),
        fetch_disclosures_and_news(sym),
    )

    snap = build_evidence_snapshot(
        session_id="verify_test",
        sym=sym,
        quote=quote,
        tech=tech,
        kline_source=k_src,
        fundamental=fin,
        capital=cap,
        news_disc=news,
    )
    print("\n" + snap.fact_sheet.to_compact_prompt_block())
    print(f"\n[2] 生成只读证据数: {len(snap.evidences)}, 前复权K线条数: {len(snap.kline_series)}")
    for ev in snap.evidences:
        print(f" - [{ev.evidence_id}] {ev.title} ({ev.status}): {ev.summary[:100]}...")


if __name__ == "__main__":
    asyncio.run(main())
