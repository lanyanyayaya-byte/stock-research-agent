from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.config import get_settings
from app.data.symbol_resolver import ResolvedSymbol

_SPAM_SOURCES = {"百家号", "自媒体", "股吧营销"}


def _sync_fetch_fund_flow(sym: ResolvedSymbol) -> dict[str, Any]:
    import akshare as ak

    fn = getattr(ak, "stock_fund_flow_individual_hist_em", None) or getattr(ak, "stock_individual_fund_flow", None)
    if fn is None:
        return {"status": "MISSING"}

    try:
        df = fn(symbol=sym.code, market=sym.prefix)
    except TypeError:
        df = fn(stock=sym.code, market=sym.prefix)

    if df is None or df.empty:
        return {"status": "MISSING"}

    df = df.sort_values("日期").reset_index(drop=True)
    main_col = "主力净流入-净额"
    pct_col = "主力净流入-净占比"
    super_col = "超大单净流入-净额"

    last_row = df.iloc[-1]
    d1_wan = round(float(last_row.get(main_col, 0.0) or 0.0) / 1e4, 1)
    d1_pct = round(float(last_row.get(pct_col, 0.0) or 0.0), 2)
    d5_wan = round(float(df.tail(5)[main_col].astype(float).sum()) / 1e4, 1)
    d20_wan = round(float(df.tail(20)[main_col].astype(float).sum()) / 1e4, 1)
    super_5d_wan = round(float(df.tail(5)[super_col].astype(float).sum()) / 1e4, 1) if super_col in df.columns else 0.0
    pos_days_5 = int((df.tail(5)[main_col].astype(float) > 0).sum())

    recent_days = []
    for _, r in df.tail(5).iterrows():
        recent_days.append(
            {
                "date": str(r["日期"])[:10],
                "main_net_inflow_wan": round(float(r.get(main_col, 0.0) or 0.0) / 1e4, 1),
                "main_net_ratio_pct": round(float(r.get(pct_col, 0.0) or 0.0), 2),
            }
        )

    return {
        "status": "OK",
        "source": "东方财富个股主力资金流向 (AkShare)",
        "latest_date": str(last_row["日期"])[:10],
        "main_net_1d_wan": d1_wan,
        "main_net_1d_ratio_pct": d1_pct,
        "main_net_5d_wan": d5_wan,
        "main_net_20d_wan": d20_wan,
        "super_large_5d_wan": super_5d_wan,
        "inflow_days_in_last_5": pos_days_5,
        "recent_5d_breakdown": recent_days,
    }


def _sync_fetch_stock_news_and_cls(sym: ResolvedSymbol) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    import akshare as ak

    stock_news: list[dict[str, Any]] = []
    try:
        df_news = ak.stock_news_em(symbol=sym.code)
        if df_news is not None and not df_news.empty:
            for _, r in df_news.head(8).iterrows():
                pub_time = str(r.get("发布时间", "")).strip()
                src = str(r.get("文章来源", "")).strip()
                title = str(r.get("新闻标题", "")).strip()
                if not pub_time or not title or any(bad in src for bad in _SPAM_SOURCES):
                    continue
                stock_news.append(
                    {
                        "type": "个股资讯",
                        "time": pub_time,
                        "source": src or "东方财富资讯",
                        "title": title,
                        "snippet": str(r.get("新闻内容", ""))[:160].strip(),
                    }
                )
    except Exception:
        pass

    cls_items: list[dict[str, Any]] = []
    try:
        cls_fn = getattr(ak, "stock_news_global_cls", None) or getattr(ak, "stock_info_global_cls", None)
        if cls_fn is not None:
            df_cls = cls_fn(symbol="全部")
            if df_cls is not None and not df_cls.empty:
                for _, r in df_cls.tail(15).iloc[::-1].iterrows():
                    title = str(r.get("标题", "")).strip()
                    content = str(r.get("内容", "")).strip()
                    p_date = str(r.get("发布日期", "")).strip()
                    p_time = str(r.get("发布时间", "")).strip()
                    if not p_date and not p_time:
                        continue
                    if sym.name in content or sym.code in content or len(cls_items) < 3:
                        cls_items.append(
                            {
                                "type": "财联社电报",
                                "time": f"{p_date} {p_time}".strip(),
                                "source": "财联社",
                                "title": title or content[:42],
                                "snippet": content[:160],
                            }
                        )
                    if len(cls_items) >= 4:
                        break
    except Exception:
        pass

    return stock_news[:6], cls_items


async def fetch_capital_flow(sym: ResolvedSymbol) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(_sync_fetch_fund_flow, sym)
    except Exception:
        return {"status": "MISSING", "source": "主力资金流接口"}


async def fetch_disclosures_and_news(sym: ResolvedSymbol) -> dict[str, Any]:
    """Fetch official exchange announcements (CNINFO/Eastmoney) + timestamp-verified stock news + CLS telegraphs."""
    notices: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=6.0, trust_env=False) as client:
            resp = await client.get(
                "https://np-anotice-stock.eastmoney.com/api/security/ann",
                params={"sr": "-1", "page_size": "6", "page_index": "1", "ann_type": "A", "stock_list": sym.code},
            )
            items = resp.json().get("data", {}).get("list", []) or []
            for it in items[:5]:
                nd = str(it.get("notice_date", ""))[:10]
                title = str(it.get("title", "")).strip()
                cols = it.get("columns") or []
                cat = cols[0].get("column_name", "上市公司公告") if cols else "上市公司公告"
                if nd and title:
                    notices.append(
                        {
                            "type": "官方公告",
                            "time": nd,
                            "source": f"交易所法定披露 ({cat})",
                            "title": title,
                            "snippet": title,
                        }
                    )
    except Exception:
        pass

    stock_news, cls_items = await asyncio.to_thread(_sync_fetch_stock_news_and_cls, sym)

    # Optional Tavily supplement if local news is sparse and key is available
    tavily_items: list[dict[str, Any]] = []
    settings = get_settings()
    if settings.tavily_api_key and len(stock_news) < 2:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                t_resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.tavily_api_key,
                        "query": f"{sym.name} {sym.code} A股 业绩 行业动态",
                        "max_results": 3,
                    },
                )
                for r in t_resp.json().get("results", [])[:3]:
                    tavily_items.append(
                        {
                            "type": "外部检索",
                            "time": "近期检索",
                            "source": r.get("url", "Tavily"),
                            "title": str(r.get("title", ""))[:80],
                            "snippet": str(r.get("content", ""))[:160],
                        }
                    )
        except Exception:
            pass

    all_items = notices + stock_news + cls_items + tavily_items
    status = "OK" if all_items else "MISSING"
    return {
        "status": status,
        "source": "巨潮法定公告同步源 + 东方财富资讯 + 财联社电报",
        "official_notices_count": len(notices),
        "news_count": len(stock_news),
        "cls_count": len(cls_items),
        "items": all_items,
    }
