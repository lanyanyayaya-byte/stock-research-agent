from __future__ import annotations

import asyncio
from typing import Any

import pandas as pd

from app.data.symbol_resolver import ResolvedSymbol


def _to_num(val: Any) -> float | None:
    if val is None or pd.isna(val) or val == "" or val == "--":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _calc_yoy(cur: float | None, prev_yr: float | None) -> float | None:
    if cur is None or prev_yr is None or abs(prev_yr) < 1e-6:
        return None
    return round(((cur - prev_yr) / abs(prev_yr)) * 100.0, 2)


def _sync_fetch_financial_abstract(code: str) -> dict[str, Any]:
    import akshare as ak

    df = ak.stock_financial_abstract(symbol=code)
    if df is None or df.empty or len(df.columns) < 3:
        return {"status": "MISSING"}

    period_cols = [c for c in df.columns if str(c).isdigit() and len(str(c)) == 8]
    if not period_cols:
        return {"status": "MISSING"}

    latest_p = period_cols[0]
    yoy_target_p = f"{int(latest_p[:4]) - 1}{latest_p[4:]}"
    has_yoy_col = yoy_target_p in df.columns

    lookup: dict[str, tuple[float | None, float | None]] = {}
    for _, row in df.iterrows():
        ind_name = str(row.get("指标", "")).strip()
        if ind_name and ind_name not in lookup:
            v_cur = _to_num(row.get(latest_p))
            v_prev = _to_num(row.get(yoy_target_p)) if has_yoy_col else None
            lookup[ind_name] = (v_cur, v_prev)

    rev_cur, rev_prev = lookup.get("营业总收入", (None, None))
    np_cur, np_prev = lookup.get("归母净利润", (None, None))
    ded_cur, ded_prev = lookup.get("扣非净利润", (None, None))
    ocf_cur, _ = lookup.get("经营现金流量净额", (None, None))
    roe_cur, _ = lookup.get("净资产收益率(ROE)", (None, None))
    gm_cur, _ = lookup.get("毛利率", (None, None))
    nm_cur, _ = lookup.get("销售净利率", (None, None))
    debt_cur, _ = lookup.get("资产负债率", (None, None))
    eps_cur, _ = lookup.get("基本每股收益", (None, None))

    return {
        "status": "OK",
        "source": "东方财富 / 交易所定期财务报表 (AkShare)",
        "report_period": latest_p,
        "revenue_yi": round(rev_cur / 1e8, 2) if rev_cur is not None else None,
        "revenue_yoy_pct": _calc_yoy(rev_cur, rev_prev),
        "net_profit_yi": round(np_cur / 1e8, 2) if np_cur is not None else None,
        "net_profit_yoy_pct": _calc_yoy(np_cur, np_prev),
        "deducted_np_yi": round(ded_cur / 1e8, 2) if ded_cur is not None else None,
        "deducted_np_yoy_pct": _calc_yoy(ded_cur, ded_prev),
        "operating_cashflow_yi": round(ocf_cur / 1e8, 2) if ocf_cur is not None else None,
        "roe_pct": round(roe_cur, 2) if roe_cur is not None else None,
        "gross_margin_pct": round(gm_cur, 2) if gm_cur is not None else None,
        "net_margin_pct": round(nm_cur, 2) if nm_cur is not None else None,
        "debt_to_asset_pct": round(debt_cur, 2) if debt_cur is not None else None,
        "basic_eps": round(eps_cur, 3) if eps_cur is not None else None,
    }


async def fetch_fundamental_and_valuation(sym: ResolvedSymbol, quote: dict[str, Any] | None = None) -> dict[str, Any]:
    """Combine official financial statements with Level-1 PE-TTM, PB, and Market Cap."""
    try:
        fin = await asyncio.to_thread(_sync_fetch_financial_abstract, sym.code)
    except Exception:
        fin = {"status": "MISSING"}

    if quote and quote.get("status") == "OK":
        fin["pe_ttm"] = quote.get("pe_ttm")
        fin["pb"] = quote.get("pb")
        fin["total_market_cap_yi"] = quote.get("total_market_cap_yi")
        fin["float_market_cap_yi"] = quote.get("float_market_cap_yi")
        if fin.get("status") == "MISSING" and quote.get("pe_ttm") is not None:
            fin["status"] = "PARTIAL"
            fin["source"] = "腾讯证券官方估值口径 (财报明细暂缺)"

    return fin
