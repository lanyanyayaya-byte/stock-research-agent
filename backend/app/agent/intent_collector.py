from __future__ import annotations

import asyncio
import json
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.state import ResearchState
from app.config import get_settings
from app.core.exceptions import ComplianceBlockedError, DataSourceUnavailableError
from app.core.llm_gateway import get_model_gateway
from app.core.tracing import get_current_trace, trace_span
from app.data.snapshot_builder import build_evidence_snapshot
from app.data.symbol_resolver import resolve_stock_symbol
from app.schemas.agents import IntentParseResult
from app.services.events import event_bus
from app.tools.executor import tool_executor
from app.tools.registry import get_openai_tool_schemas, get_registered_tool


async def intent_and_collect_node(state: ResearchState) -> dict[str, Any]:
    """
    STEP 01:
    1. LLM Intent Recognition (extract stock target, 1w/1m horizon, focus, compliance check);
    2. ReAct Tool Calling Loop via ToolExecutor to gather market quote, qfq K-line indicators,
       financial statements, capital flow, and official disclosures;
    3. Freeze immutable EvidenceSnapshot (E01..E05) + 300-word FactSheet.
    """
    session_id = state["session_id"]
    user_query = state["user_query"]
    req_horizon = state.get("horizon", "1w")
    req_focus = state.get("analysis_focus", "comprehensive")

    event_bus.check_cancelled(session_id)
    await event_bus.publish(
        session_id,
        "stage_update",
        {"stage": 1, "title": "需求识别", "status": "running", "detail": "正在解析股票标的、研判周期与合规边界…"},
    )

    gateway = get_model_gateway()

    # 1. Structured Intent Parsing
    async with trace_span("STEP_01_需求与意图识别", "intent_parser") as span:
        intent_msgs: list[BaseMessage] = [
            SystemMessage(
                content=(
                    "你是股票投研系统的前置意图解析器。请从用户问题中提取目标股票名称或代码（stock_Hint）、"
                    "研判时间周期（若用户明确提到一个月/月度/中期则为 '1m'，提到一周/下周/短期则为 '1w'，未提及则采用默认周期）、"
                    "分析侧重偏好，并检查是否包含索要未公开内幕消息或操纵股价等违法违规诉求。"
                )
            ),
            HumanMessage(content=f"用户问题: {user_query}\n前端选定默认周期: {req_horizon}\n前端选定侧重: {req_focus}"),
        ]
        intent_res, meta = await gateway.ainvoke_structured(intent_msgs, IntentParseResult, tier="fast")
        span.model_used = meta.model_used
        span.fallback_from = meta.fallback_from
        span.tokens = meta.total_tokens

    if intent_res.compliance_blocked:
        raise ComplianceBlockedError(intent_res.compliance_reason or "请求涉及违规内幕或操纵市场诉求，已拦截")

    # Resolve standardized A-share symbol
    try:
        resolved = await resolve_stock_symbol(intent_res.stock_Hint or user_query)
    except Exception:
        resolved = await resolve_stock_symbol(user_query)

    # Respect explicit frontend selector unless user explicitly asked for the opposite horizon in text
    horizon = req_horizon
    if "一个月" in user_query or "一月" in user_query or "下个月" in user_query:
        horizon = "1m"
    elif "一周" in user_query or "下周" in user_query:
        horizon = "1w"

    trace_ctx = get_current_trace()
    if trace_ctx is not None:
        trace_ctx.symbol = resolved.full_symbol
        trace_ctx.horizon = horizon

    await event_bus.publish(
        session_id,
        "stage_update",
        {
            "stage": 1,
            "title": "需求识别",
            "status": "done",
            "symbol": resolved.full_symbol,
            "stock_name": resolved.name,
            "market": resolved.market_label,
            "horizon": horizon,
            "detail": f"已锁定标的 {resolved.name} ({resolved.full_symbol}) · 周期 {'未来一周' if horizon == '1w' else '未来一月'}",
        },
    )

    # 2. ReAct Centralized Data Collection Loop
    event_bus.check_cancelled(session_id)
    await event_bus.publish(
        session_id,
        "stage_update",
        {"stage": 2, "title": "集中数据采集", "status": "running", "detail": "ReAct 智能体正在调用工具采集前复权行情、财报与公告…"},
    )

    tool_schemas = get_openai_tool_schemas("intent_collector")
    collected_results: dict[str, dict[str, Any]] = {}
    settings = get_settings()

    react_msgs: list[BaseMessage] = [
        SystemMessage(
            content=(
                "你是投研系统的【ReAct 集中数据采集 Agent】（全系统唯一允许调用外部数据工具的节点）。\n"
                f"目标标的: {resolved.name} ({resolved.full_symbol})，研判周期: {'未来一周(1w)' if horizon == '1w' else '未来一月(1m)'}，侧重: {req_focus}。\n"
                "请按需调用工具搜集构建统一数据快照所需的证据（建议一次性并行调用所需的行情盘口、前复权K线技术指标、财务估值、主力资金流与法定公告快讯工具）。\n"
                "当所需维度采集完毕后，输出简短的采集完成确认即可。"
            )
        ),
        HumanMessage(content=f"请为 {resolved.name} ({resolved.full_symbol}) 搜集研判数据。用户问题：{user_query}"),
    ]

    async with trace_span("STEP_01_ReAct集中数据采集", "react_collector") as span:
        steps_run = 0
        total_react_tokens = 0
        last_model = "internal"
        for _ in range(min(3, settings.react_collector_max_steps)):
            event_bus.check_cancelled(session_id)
            ai_msg, r_meta = await gateway.ainvoke_messages(react_msgs, tier="primary", tools=tool_schemas)
            total_react_tokens += r_meta.total_tokens
            last_model = r_meta.model_used
            if r_meta.fallback_from:
                span.fallback_from = r_meta.fallback_from

            react_msgs.append(ai_msg)
            tool_calls = getattr(ai_msg, "tool_calls", None) or []
            if not tool_calls:
                break

            steps_run += 1

            async def _run_one_call(tc: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
                t_name = tc.get("name", "")
                t_args = tc.get("args") or {}
                if isinstance(t_args, str):
                    try:
                        t_args = json.loads(t_args)
                    except Exception:
                        t_args = {}
                t_args.setdefault("symbol", resolved.code)
                reg_tool = get_registered_tool(t_name)
                if reg_tool is None:
                    return tc.get("id", t_name), t_name, {"status": "INVALID_TOOL", "error": f"未知工具 {t_name}"}
                res = await tool_executor.execute(
                    session_id=session_id,
                    caller_node="intent_collector",
                    tool=reg_tool,
                    raw_args=t_args,
                )
                return tc.get("id", t_name), t_name, res

            call_outputs = await asyncio.gather(*[_run_one_call(tc) for tc in tool_calls])
            for tc_id, t_name, res in call_outputs:
                collected_results[t_name] = res
                brief = {"status": res.get("status"), "source": res.get("source", "")}
                react_msgs.append(ToolMessage(content=json.dumps(brief, ensure_ascii=False), tool_call_id=tc_id))

            if len(collected_results) >= 4:
                break

        # Deterministic baseline guarantee: ensure core dimensions are present in the unified snapshot
        mandatory_tools = [
            "collect_realtime_quote",
            "collect_qfq_technical",
            "collect_financial_valuation",
            "collect_capital_flow",
            "collect_disclosures_news",
        ]
        missing_tools = [t for t in mandatory_tools if t not in collected_results]
        if missing_tools:
            async def _fill_tool(t_name: str) -> tuple[str, dict[str, Any]]:
                reg = get_registered_tool(t_name)
                assert reg is not None
                r = await tool_executor.execute(
                    session_id=session_id,
                    caller_node="intent_collector",
                    tool=reg,
                    raw_args={"symbol": resolved.code},
                )
                return t_name, r

            filled = await asyncio.gather(*[_fill_tool(t) for t in missing_tools])
            for t_name, r in filled:
                collected_results[t_name] = r

        span.model_used = last_model
        span.tokens = total_react_tokens
        span.detail = {"react_rounds": steps_run, "tools_collected": list(collected_results.keys())}

    quote_res = collected_results.get("collect_realtime_quote", {"status": "MISSING"})
    tech_res = collected_results.get("collect_qfq_technical", {"status": "MISSING"})
    fin_res = collected_results.get("collect_financial_valuation", {"status": "MISSING"})
    cap_res = collected_results.get("collect_capital_flow", {"status": "MISSING"})
    news_res = collected_results.get("collect_disclosures_news", {"status": "MISSING"})

    if quote_res.get("status") != "OK" and tech_res.get("status") != "OK":
        raise DataSourceUnavailableError(f"无法获取 {resolved.name} ({resolved.full_symbol}) 的核心行情与前复权 K 线数据")

    snapshot = build_evidence_snapshot(
        session_id=session_id,
        sym=resolved,
        quote=quote_res,
        tech=tech_res,
        kline_source=tech_res.get("kline_source", "AkShare 前复权日K线"),
        fundamental=fin_res,
        capital=cap_res,
        news_disc=news_res,
    )
    tool_executor.clear_session_cache(session_id)
    snap_dict = snapshot.model_dump()

    await event_bus.publish(
        session_id,
        "snapshot_ready",
        {
            "stage": 2,
            "snapshot": snap_dict,
            "detail": f"已冻结只读快照 {snapshot.snapshot_id}（共 {len(snapshot.evidences)} 项权威证据）",
        },
    )

    return {
        "symbol": resolved.full_symbol,
        "stock_name": resolved.name,
        "market_label": resolved.market_label,
        "horizon": horizon,
        "core_question": intent_res.core_question or user_query,
        "evidence_snapshot": snap_dict,
        "reanalysis_count": 0,
        "current_debate_round": 0,
        "bull_history": [],
        "bear_history": [],
        "debate_transcript": [],
        "quality_review_logs": [],
    }
