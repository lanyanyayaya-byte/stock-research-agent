from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass

import httpx

from app.core.exceptions import SymbolResolutionError

_NOISE_PATTERNS = [
    r"帮我|给我|请|分析一下|分析|研判|看看|预测|判断|评估|研究",
    r"未来一周|未来一个月|未来一月|一周内|一月内|一个月|下周|下个月|近期|短期|中期",
    r"股票|股价|走势|涨跌|方向|趋势|行情|能买吗|怎么样|如何|的投资价值|的",
]


@dataclass
class ResolvedSymbol:
    code: str  # "002371"
    prefix: str  # "sz" | "sh" | "bj"
    full_symbol: str  # "002371.SZ"
    name: str  # "北方华创"
    market_label: str  # "深证A股" | "上证A股" | "北证A股"


def _infer_prefix_from_code(code: str) -> tuple[str, str]:
    if code.startswith(("6", "9")):
        return "sh", "上证A股"
    if code.startswith(("0", "2", "3")):
        return "sz", "深证A股"
    if code.startswith(("4", "8")):
        return "bj", "北证A股"
    return "sz", "深证A股"


def _clean_candidate_keyword(raw: str) -> str:
    s = raw.strip()
    for pat in _NOISE_PATTERNS:
        s = re.sub(pat, " ", s, flags=re.IGNORECASE)
    tokens = [t.strip() for t in re.split(r"[\s,，。？?!！、/]+", s) if t.strip()]
    return tokens[0] if tokens else raw.strip()[:12]


async def resolve_stock_symbol(hint_or_query: str) -> ResolvedSymbol:
    """Resolve A-share stock name, nickname, pinyin, or 6-digit code into standardized ResolvedSymbol."""
    raw = hint_or_query.strip()
    if not raw:
        raise SymbolResolutionError("未提供股票名称或代码")

    # 1. Explicit prefixed/suffixed or bare 6-digit A-share code
    m_pref = re.search(r"(?:(sh|sz|bj)\s*(\d{6})|(\d{6})\.(sh|sz|bj|ss))", raw, flags=re.IGNORECASE)
    m_bare = re.search(r"(?<!\d)(\d{6})(?!\d)", raw)

    code: str | None = None
    prefix: str | None = None
    if m_pref:
        if m_pref.group(2):
            prefix = m_pref.group(1).lower()
            code = m_pref.group(2)
        else:
            code = m_pref.group(3)
            suf = m_pref.group(4).lower()
            prefix = "sh" if suf == "ss" else suf
    elif m_bare:
        code = m_bare.group(1)
        prefix, _ = _infer_prefix_from_code(code)

    async with httpx.AsyncClient(timeout=6.0, trust_env=False) as client:
        if code and prefix:
            _, market_label = _infer_prefix_from_code(code)
            resp = await client.get(f"https://qt.gtimg.cn/q={prefix}{code}")
            parts = resp.text.split("~")
            if len(parts) > 3 and parts[1].strip():
                return ResolvedSymbol(
                    code=code,
                    prefix=prefix,
                    full_symbol=f"{code}.{prefix.upper()}",
                    name=parts[1].strip(),
                    market_label=market_label,
                )

        # 2. Fuzzy search via Tencent Smartbox (handles Chinese names, nicknames like '茅台', pinyin)
        candidates = [_clean_candidate_keyword(raw)]
        if raw != candidates[0] and len(raw) <= 10:
            candidates.append(raw)

        for kw in candidates:
            if not kw:
                continue
            url = f"https://smartbox.gtimg.cn/s3/?v=2&t=gp&q={urllib.parse.quote(kw)}"
            resp = await client.get(url)
            text = resp.text.strip()
            # Decode \uXXXX sequences returned by smartbox
            if "\\u" in text:
                try:
                    text = text.encode("utf-8").decode("unicode_escape")
                except Exception:
                    pass
            m_val = re.search(r'v_hint="([^"]+)"', text)
            if not m_val or m_val.group(1) == "N":
                continue
            entries = m_val.group(1).split("^")
            for entry in entries:
                fields = entry.split("~")
                if len(fields) >= 5:
                    mkt = fields[0].lower()
                    c_code = fields[1].strip()
                    c_name = fields[2].strip()
                    sec_type = fields[4].upper()
                    if mkt in ("sh", "sz", "bj") and re.fullmatch(r"\d{6}", c_code) and sec_type.startswith("GP"):
                        _, market_label = _infer_prefix_from_code(c_code)
                        return ResolvedSymbol(
                            code=c_code,
                            prefix=mkt,
                            full_symbol=f"{c_code}.{mkt.upper()}",
                            name=c_name,
                            market_label=market_label,
                        )

    raise SymbolResolutionError(f"无法识别 A 股标的 '{hint_or_query}'，请输入准确的股票简称或 6 位股票代码（如 002371、贵州茅台）")
