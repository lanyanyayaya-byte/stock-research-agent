from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from typing import Any

import httpx
import pandas as pd

from app.data.symbol_resolver import ResolvedSymbol

os.environ.setdefault("NO_PROXY", "*")
os.environ.setdefault("no_proxy", "*")


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None or val == "" or val == "-":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


async def fetch_realtime_quote(sym: ResolvedSymbol) -> dict[str, Any]:
    """Fetch Level-1 real-time snapshot, 5-level bid/ask orderbook, and official PE-TTM/PB/MarketCap."""
    async with httpx.AsyncClient(timeout=6.0, trust_env=False) as client:
        resp = await client.get(f"https://qt.gtimg.cn/q={sym.prefix}{sym.code}")
        parts = resp.text.split("~")
        if len(parts) < 47 or not parts[3]:
            return {"status": "MISSING", "source": "腾讯Level-1实时行情"}

        now_price = _safe_float(parts[3], 0.0) or 0.0
        prev_close = _safe_float(parts[4], now_price) or now_price
        open_price = _safe_float(parts[5], now_price) or now_price
        vol_hands = _safe_float(parts[6], 0.0) or 0.0

        bids = []
        asks = []
        total_bid_vol = 0.0
        total_ask_vol = 0.0
        for level in range(5):
            bp = _safe_float(parts[9 + level * 2], 0.0) or 0.0
            bv = _safe_float(parts[10 + level * 2], 0.0) or 0.0
            ap = _safe_float(parts[19 + level * 2], 0.0) or 0.0
            av = _safe_float(parts[20 + level * 2], 0.0) or 0.0
            total_bid_vol += bv
            total_ask_vol += av
            bids.append({"level": f"买{level + 1}", "price": bp, "volume_hands": int(bv)})
            asks.append({"level": f"卖{level + 1}", "price": ap, "volume_hands": int(av)})

        imbalance_pct = (
            round(((total_bid_vol - total_ask_vol) / (total_bid_vol + total_ask_vol)) * 100.0, 2)
            if (total_bid_vol + total_ask_vol) > 0
            else 0.0
        )

        raw_ts = parts[30].strip()
        quote_time = (
            f"{raw_ts[:4]}-{raw_ts[4:6]}-{raw_ts[6:8]} {raw_ts[8:10]}:{raw_ts[10:12]}:{raw_ts[12:14]}"
            if len(raw_ts) == 14
            else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )

        return {
            "status": "OK",
            "source": "腾讯证券 Level-1 实时盘口",
            "quote_time": quote_time,
            "latest_price": now_price,
            "prev_close": prev_close,
            "open_price": open_price,
            "high_price": _safe_float(parts[33], now_price) or now_price,
            "low_price": _safe_float(parts[34], now_price) or now_price,
            "change_amount": _safe_float(parts[31], 0.0) or 0.0,
            "change_pct": _safe_float(parts[32], 0.0) or 0.0,
            "volume_hands": vol_hands,
            "amount_wan": _safe_float(parts[37], 0.0) or 0.0,
            "turnover_rate_pct": _safe_float(parts[38]),
            "pe_ttm": _safe_float(parts[39]),
            "amplitude_pct": _safe_float(parts[43]),
            "float_market_cap_yi": _safe_float(parts[44]),
            "total_market_cap_yi": _safe_float(parts[45]),
            "pb": _safe_float(parts[46]),
            "volume_ratio": _safe_float(parts[49]) if len(parts) > 49 else None,
            "orderbook": {
                "bids": bids,
                "asks": asks,
                "total_bid_hands": int(total_bid_vol),
                "total_ask_hands": int(total_ask_vol),
                "order_imbalance_pct": imbalance_pct,
            },
        }


def _sync_fetch_qfq_df(sym: ResolvedSymbol, days: int) -> tuple[pd.DataFrame, str]:
    import akshare as ak

    end_dt = datetime.now()
    start_dt = end_dt - timedelta(days=days)
    start_str = start_dt.strftime("%Y%m%d")
    end_str = end_dt.strftime("%Y%m%d")

    # Source 1: AkShare Tencent qfq K-line (fast & immune to Eastmoney anti-crawl drops)
    try:
        df = ak.stock_zh_a_hist_tx(
            symbol=f"{sym.prefix}{sym.code}",
            start_date=start_str,
            end_date=end_str,
            adjust="qfq",
        )
        if df is not None and not df.empty:
            out = pd.DataFrame(
                {
                    "date": df["date"].astype(str),
                    "open": df["open"].astype(float),
                    "close": df["close"].astype(float),
                    "high": df["high"].astype(float),
                    "low": df["low"].astype(float),
                    "volume": df.get("volume", df.get("amount", 0.0)).astype(float),
                    "amount": df.get("amount", 0.0).astype(float),
                }
            )
            return out, "AkShare (腾讯前复权日K线 adjust=qfq)"
    except Exception:
        pass

    # Source 2: AkShare Eastmoney qfq K-line
    try:
        hist_fn = getattr(ak, "stock_zh_a_hist_em", None) or getattr(ak, "stock_zh_a_hist")
        df_em = hist_fn(
            symbol=sym.code,
            period="daily",
            start_date=start_str,
            end_date=end_str,
            adjust="qfq",
        )
        if df_em is not None and not df_em.empty:
            out = pd.DataFrame(
                {
                    "date": df_em["日期"].astype(str),
                    "open": df_em["开盘"].astype(float),
                    "close": df_em["收盘"].astype(float),
                    "high": df_em["最高"].astype(float),
                    "low": df_em["最低"].astype(float),
                    "volume": df_em["成交量"].astype(float),
                    "amount": df_em["成交额"].astype(float),
                }
            )
            return out, "AkShare (东方财富前复权日K线 adjust=qfq)"
    except Exception:
        pass

    # Source 3: BaoStock qfq K-line (adjustflag="2")
    try:
        import baostock as bs

        bs.login()
        try:
            rs = bs.query_history_k_data_plus(
                f"{sym.prefix}.{sym.code}",
                "date,open,high,low,close,volume,amount",
                start_date=start_dt.strftime("%Y-%m-%d"),
                end_date=end_dt.strftime("%Y-%m-%d"),
                frequency="d",
                adjustflag="2",
            )
            rows = []
            while rs.error_code == "0" and rs.next():
                rows.append(rs.get_row_data())
            if rows:
                df_bs = pd.DataFrame(rows, columns=rs.fields)
                for col in ["open", "high", "low", "close", "volume", "amount"]:
                    df_bs[col] = pd.to_numeric(df_bs[col], errors="coerce").fillna(0.0)
                return df_bs, "BaoStock (证券宝前复权日K线 adjustflag=2)"
        finally:
            bs.logout()
    except Exception:
        pass

    return pd.DataFrame(), "MISSING"


async def fetch_qfq_klines(sym: ResolvedSymbol, quote: dict[str, Any] | None = None, days: int = 180) -> tuple[pd.DataFrame, str]:
    """Fetch forward-adjusted (qfq) daily K-lines and merge intraday live candle if market is open."""
    df, source_name = await asyncio.to_thread(_sync_fetch_qfq_df, sym, days)
    if df.empty:
        return df, source_name

    # Merge intraday snapshot bar if quote is newer than last historical trading date
    if quote and quote.get("status") == "OK" and quote.get("latest_price", 0) > 0:
        q_date = str(quote.get("quote_time", ""))[:10]
        last_date = str(df["date"].iloc[-1])[:10]
        if q_date and q_date > last_date and quote.get("open_price", 0) > 0:
            intraday_row = pd.DataFrame(
                [
                    {
                        "date": q_date,
                        "open": float(quote["open_price"]),
                        "close": float(quote["latest_price"]),
                        "high": float(quote["high_price"]),
                        "low": float(quote["low_price"]),
                        "volume": float(quote.get("volume_hands", 0.0)) * 100.0,
                        "amount": float(quote.get("amount_wan", 0.0)) * 10000.0,
                    }
                ]
            )
            df = pd.concat([df, intraday_row], ignore_index=True)

    return df, source_name
