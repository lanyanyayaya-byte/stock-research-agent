from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.data.capital_news_provider import fetch_capital_flow, fetch_disclosures_and_news
from app.data.fundamental_provider import fetch_fundamental_and_valuation
from app.data.indicators import compute_technical_indicators
from app.data.market_provider import fetch_qfq_klines, fetch_realtime_quote
from app.data.symbol_resolver import resolve_stock_symbol
from app.tools.executor import RegisteredTool


class SymbolArg(BaseModel):
    symbol: str = Field(..., description="A股6位股票代码或标准代码，如 '002371' 或 '002371.SZ'")


class KlineArg(BaseModel):
    symbol: str = Field(..., description="A股6位股票代码或标准代码，如 '002371.SZ'")
    lookback_days: int = Field(default=180, ge=60, le=365, description="前复权历史K线回溯自然日天数")


async def _handle_realtime_quote(symbol: str) -> dict[str, Any]:
    sym = await resolve_stock_symbol(symbol)
    return await fetch_realtime_quote(sym)


async def _handle_qfq_technical(symbol: str, lookback_days: int = 180) -> dict[str, Any]:
    sym = await resolve_stock_symbol(symbol)
    quote = await fetch_realtime_quote(sym)
    df, source_name = await fetch_qfq_klines(sym, quote=quote, days=lookback_days)
    tech = compute_technical_indicators(df)
    tech["kline_source"] = source_name
    return tech


async def _handle_financial_valuation(symbol: str) -> dict[str, Any]:
    sym = await resolve_stock_symbol(symbol)
    quote = await fetch_realtime_quote(sym)
    return await fetch_fundamental_and_valuation(sym, quote=quote)


async def _handle_capital_flow(symbol: str) -> dict[str, Any]:
    sym = await resolve_stock_symbol(symbol)
    return await fetch_capital_flow(sym)


async def _handle_disclosures_news(symbol: str) -> dict[str, Any]:
    sym = await resolve_stock_symbol(symbol)
    return await fetch_disclosures_and_news(sym)


STOCK_COLLECTION_TOOLS: dict[str, RegisteredTool] = {
    "collect_realtime_quote": RegisteredTool(
        name="collect_realtime_quote",
        description="获取目标股票盘中实时现价、涨跌幅、换手率、量比、官方PE-TTM/PB及五档买卖盘口快照(E01)",
        args_schema=SymbolArg,
        handler=_handle_realtime_quote,
    ),
    "collect_qfq_technical": RegisteredTool(
        name="collect_qfq_technical",
        description="获取目标股票强制前复权(qfq)历史日K线并由本地引擎精确计算MA/MACD/RSI/KDJ/BOLL/ATR技术指标(E02)",
        args_schema=KlineArg,
        handler=_handle_qfq_technical,
    ),
    "collect_financial_valuation": RegisteredTool(
        name="collect_financial_valuation",
        description="获取目标股票最新定期财务报表核心指标(营收/净利同比增速、ROE、毛利率、现金流、负债率)及官方估值(E03)",
        args_schema=SymbolArg,
        handler=_handle_financial_valuation,
    ),
    "collect_capital_flow": RegisteredTool(
        name="collect_capital_flow",
        description="获取目标股票近1日/5日/20日主力与超大单资金净流入及净占比明细(E04)",
        args_schema=SymbolArg,
        handler=_handle_capital_flow,
    ),
    "collect_disclosures_news": RegisteredTool(
        name="collect_disclosures_news",
        description="获取目标股票近期交易所法定披露公告、东方财富正规个股资讯与财联社市场电报(E05)",
        args_schema=SymbolArg,
        handler=_handle_disclosures_news,
    ),
}
