from __future__ import annotations

import pandas as pd
import pytest
from httpx import ASGITransport, AsyncClient

from app.agent.context import build_subagent_isolated_messages
from app.agent.quality_gate import _deterministic_audit, route_after_quality_gate
from app.data.indicators import compute_technical_indicators
from app.data.symbol_resolver import resolve_stock_symbol
from app.database import init_db
from app.main import app
from app.schemas.evidence import EvidenceItem, EvidenceSnapshot, FactSheet
from app.tools.executor import tool_executor
from app.tools.registry import get_openai_tool_schemas, get_registered_tool


def test_deterministic_qfq_indicators_math():
    """Verify deterministic pandas/numpy indicator calculations (MA, MACD, RSI, ATR) never produce NaN/errors."""
    dates = pd.date_range("2026-09-01", periods=65, freq="B")
    prices = [100.0 + i * 0.6 + (i % 5 - 2) * 0.8 for i in range(65)]
    df = pd.DataFrame(
        {
            "date": [d.strftime("%Y-%m-%d") for d in dates],
            "open": [p - 0.4 for p in prices],
            "close": prices,
            "high": [p + 1.5 for p in prices],
            "low": [p - 1.2 for p in prices],
            "volume": [150000 + i * 1000 for i in range(65)],
            "amount": [1.5e8 + i * 1e6 for i in range(65)],
        }
    )
    res = compute_technical_indicators(df)
    assert res["status"] == "OK"
    assert len(res["bars"]) == 60
    m = res["metrics"]
    assert m["ma5"] > m["ma20"] > m["ma60"]
    assert 0.0 <= m["rsi14"] <= 100.0
    assert m["atr14"] > 0
    assert m["support_ref"] < m["latest_close_qfq"] < m["resistance_ref"]


def test_strict_node_tool_permission_and_context_isolation():
    """Verify downstream Sub-Agents/Debate have zero tools and strictly isolated evidence slices."""
    assert len(get_openai_tool_schemas("intent_collector")) == 5
    assert get_openai_tool_schemas("supervisor") == []
    assert get_openai_tool_schemas("subagent_worker") == []
    assert get_openai_tool_schemas("bull_agent") == []
    assert get_openai_tool_schemas("verdict_agent") == []

    fs = FactSheet(
        symbol="002371.SZ",
        stock_name="北方华创",
        fetched_at="2026-12-19 15:00:00",
        latest_price=556.58,
        change_pct=1.66,
    )
    snap = EvidenceSnapshot(
        snapshot_id="SNAP-TEST01",
        session_id="rs_test",
        symbol="002371.SZ",
        stock_name="北方华创",
        created_at="2026-12-19 15:00:00",
        fact_sheet=fs,
        evidences=[
            EvidenceItem(
                evidence_id="E01",
                category="quote_orderbook",
                title="实时盘口",
                source="Level-1",
                captured_at="2026-12-19",
                summary="SECRET_QUOTE_DATA",
            ),
            EvidenceItem(
                evidence_id="E03",
                category="financial_valuation",
                title="财务估值",
                source="财报",
                captured_at="2026-12-19",
                summary="SECRET_FIN_DATA",
            ),
        ],
    )

    # Technical agent assigned ONLY ['E01'] must NOT see E03's SECRET_FIN_DATA
    msgs, preview = build_subagent_isolated_messages(
        agent_id="technical",
        agent_name="技术与盘口分析 Agent",
        system_prompt="Tech role",
        horizon="1w",
        task_instruction="分析短线趋势",
        assigned_evidence_ids=["E01"],
        snapshot=snap,
    )
    prompt_body = str(msgs[1].content)
    assert "SECRET_QUOTE_DATA" in prompt_body
    assert "SECRET_FIN_DATA" not in prompt_body
    assert preview["tools_mounted"] == []
    assert preview["peer_context_isolated"] is True

    # Quality gate deterministic rejection & loop-back routing test
    bad_reports = {
        "technical": {
            "agent_name": "技术与盘口分析 Agent",
            "core_finding": "看多",
            "detailed_analysis": "太短",
            "cited_evidence_ids": [],
        }
    }
    issues, retries = _deterministic_audit(snap, bad_reports)
    assert len(issues) >= 1
    assert "technical" in retries
    assert route_after_quality_gate({"quality_passed": False}) == "supervisor"
    assert route_after_quality_gate({"quality_passed": True}) == "bull_agent"


@pytest.mark.asyncio
async def test_tool_executor_permission_denial_and_live_symbol_resolution():
    """Verify ToolExecutor blocks unauthorized nodes and live symbol resolver resolves Chinese names."""
    tool = get_registered_tool("collect_realtime_quote")
    assert tool is not None
    denied = await tool_executor.execute(
        session_id="s1",
        caller_node="bull_agent",
        tool=tool,
        raw_args={"symbol": "002371"},
    )
    assert denied["status"] == "DENIED"

    sym = await resolve_stock_symbol("分析北方华创未来一周涨跌")
    assert sym.code == "002371"
    assert sym.full_symbol == "002371.SZ"
    assert "北方华创" in sym.name


@pytest.mark.asyncio
async def test_api_health_and_subagent_pool():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r1 = await ac.get("/api/health")
        assert r1.status_code == 200
        assert r1.json()["status"] == "ok"

        r2 = await ac.get("/api/sessions/subagents-pool")
        assert r2.status_code == 200
        pool = r2.json()["pool"]
        assert len(pool) == 4

        r3 = await ac.get("/api/monitor/overview")
        assert r3.status_code == 200
        assert "gateway" in r3.json()
