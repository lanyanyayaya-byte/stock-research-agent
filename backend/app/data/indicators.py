from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.schemas.evidence import KlineBar


def compute_technical_indicators(df: pd.DataFrame) -> dict[str, Any]:
    """
    Deterministic vectorized technical indicators on forward-adjusted (qfq) OHLCV DataFrame.
    Required columns: ['date', 'open', 'close', 'high', 'low', 'volume', 'amount'] sorted ascending by date.
    """
    if df.empty or len(df) < 5:
        return {"status": "MISSING", "bars": [], "metrics": {}}

    work = df.copy().sort_values("date").reset_index(drop=True)
    close = work["close"].astype(float)
    high = work["high"].astype(float)
    low = work["low"].astype(float)
    vol = work["volume"].astype(float)

    # Moving averages
    work["ma5"] = close.rolling(5, min_periods=1).mean()
    work["ma10"] = close.rolling(10, min_periods=1).mean()
    work["ma20"] = close.rolling(20, min_periods=1).mean()
    work["ma60"] = close.rolling(60, min_periods=1).mean()

    # MACD (12, 26, 9)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9, adjust=False).mean()
    macd_hist = (dif - dea) * 2.0

    # Wilder RSI (14)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi14 = (100.0 - (100.0 / (1.0 + rs))).fillna(50.0)

    # KDJ (9, 3, 3)
    low_9 = low.rolling(9, min_periods=1).min()
    high_9 = high.rolling(9, min_periods=1).max()
    denom = (high_9 - low_9).replace(0, np.nan)
    rsv = (((close - low_9) / denom) * 100.0).fillna(50.0)
    kdj_k = rsv.ewm(alpha=1 / 3, adjust=False).mean()
    kdj_d = kdj_k.ewm(alpha=1 / 3, adjust=False).mean()
    kdj_j = 3.0 * kdj_k - 2.0 * kdj_d

    # Bollinger Bands (20, 2)
    boll_mid = work["ma20"]
    boll_std = close.rolling(20, min_periods=5).std().fillna(0.0)
    boll_up = boll_mid + 2.0 * boll_std
    boll_low = boll_mid - 2.0 * boll_std

    # Wilder ATR (14)
    prev_close = close.shift(1).fillna(close)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr14 = tr.ewm(alpha=1 / 14, min_periods=5, adjust=False).mean().bfill()

    last_idx = len(work) - 1
    prev_idx = max(0, last_idx - 1)
    c_now = float(close.iloc[last_idx])
    ma5_now = round(float(work["ma5"].iloc[last_idx]), 2)
    ma10_now = round(float(work["ma10"].iloc[last_idx]), 2)
    ma20_now = round(float(work["ma20"].iloc[last_idx]), 2)
    ma60_now = round(float(work["ma60"].iloc[last_idx]), 2)

    dif_now = round(float(dif.iloc[last_idx]), 3)
    dea_now = round(float(dea.iloc[last_idx]), 3)
    hist_now = round(float(macd_hist.iloc[last_idx]), 3)
    hist_prev = round(float(macd_hist.iloc[prev_idx]), 3)

    if dif_now >= dea_now:
        macd_status = (
            f"多头红柱扩张 (DIF={dif_now}, DEA={dea_now}, MACD柱={hist_now:+})"
            if hist_now >= hist_prev
            else f"多头红柱收敛 (DIF={dif_now}, DEA={dea_now}, MACD柱={hist_now:+})"
        )
    else:
        macd_status = (
            f"空头绿柱收敛修复 (DIF={dif_now}, DEA={dea_now}, MACD柱={hist_now:+})"
            if hist_now > hist_prev
            else f"空头绿柱走弱 (DIF={dif_now}, DEA={dea_now}, MACD柱={hist_now:+})"
        )

    atr_val = round(float(atr14.iloc[last_idx]), 2)
    recent_20 = work.tail(20)
    low_20d = round(float(recent_20["low"].min()), 2)
    high_20d = round(float(recent_20["high"].max()), 2)
    vol_5d_avg = float(vol.tail(5).mean()) if len(vol) >= 5 else float(vol.mean())
    vol_20d_avg = float(vol.tail(20).mean()) if len(vol) >= 20 else float(vol.mean())
    vol_5_vs_20_pct = round(((vol_5d_avg / vol_20d_avg) - 1.0) * 100.0, 1) if vol_20d_avg > 0 else 0.0

    # Objective reference support & resistance combining 20d range, MA20, and 1.5x ATR band
    support_ref = round(max(low_20d, min(ma20_now, c_now - 1.5 * atr_val)), 2)
    if support_ref >= c_now:
        support_ref = round(min(low_20d, c_now - 1.2 * atr_val), 2)
    resistance_ref = round(min(high_20d, c_now + 1.8 * atr_val) if high_20d > c_now else c_now + 1.8 * atr_val, 2)
    if resistance_ref <= c_now:
        resistance_ref = round(max(high_20d, c_now + 1.5 * atr_val), 2)

    ret_5d = round(((c_now / float(close.iloc[max(0, last_idx - 5)])) - 1.0) * 100.0, 2)
    ret_20d = round(((c_now / float(close.iloc[max(0, last_idx - 20)])) - 1.0) * 100.0, 2)

    bars: list[KlineBar] = []
    for _, row in work.tail(60).iterrows():
        bars.append(
            KlineBar(
                date=str(row["date"])[:10],
                open=round(float(row["open"]), 2),
                close=round(float(row["close"]), 2),
                high=round(float(row["high"]), 2),
                low=round(float(row["low"]), 2),
                volume=round(float(row["volume"]), 2),
                amount=round(float(row.get("amount", 0.0) or 0.0), 2),
                ma5=round(float(row["ma5"]), 2),
                ma20=round(float(row["ma20"]), 2),
                ma60=round(float(row["ma60"]), 2),
            )
        )

    trend_alignment = (
        "均线多头排列 (现价 > MA5 > MA20 > MA60)"
        if c_now > ma5_now > ma20_now > ma60_now
        else "均线空头压制 (现价 < MA5 < MA20 < MA60)"
        if c_now < ma5_now < ma20_now < ma60_now
        else "站上中期均线震荡" if c_now >= ma20_now else "跌破20日均线调整"
    )

    metrics = {
        "latest_close_qfq": round(c_now, 2),
        "trend_alignment": trend_alignment,
        "return_5d_pct": ret_5d,
        "return_20d_pct": ret_20d,
        "ma5": ma5_now,
        "ma10": ma10_now,
        "ma20": ma20_now,
        "ma60": ma60_now,
        "macd_dif": dif_now,
        "macd_dea": dea_now,
        "macd_hist": hist_now,
        "macd_status": macd_status,
        "rsi14": round(float(rsi14.iloc[last_idx]), 2),
        "kdj_k": round(float(kdj_k.iloc[last_idx]), 2),
        "kdj_d": round(float(kdj_d.iloc[last_idx]), 2),
        "kdj_j": round(float(kdj_j.iloc[last_idx]), 2),
        "boll_upper": round(float(boll_up.iloc[last_idx]), 2),
        "boll_mid": round(float(boll_mid.iloc[last_idx]), 2),
        "boll_lower": round(float(boll_low.iloc[last_idx]), 2),
        "atr14": atr_val,
        "high_20d": high_20d,
        "low_20d": low_20d,
        "vol_5d_vs_20d_pct": vol_5_vs_20_pct,
        "support_ref": support_ref,
        "resistance_ref": resistance_ref,
        "bar_count": len(work),
    }

    return {"status": "OK", "bars": bars, "metrics": metrics}
