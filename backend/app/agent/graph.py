from __future__ import annotations

from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from app.agent.debate import bear_agent_node, bull_agent_node, route_after_bear
from app.agent.intent_collector import intent_and_collect_node
from app.agent.quality_gate import quality_gate_node, route_after_quality_gate
from app.agent.state import ResearchState
from app.agent.supervisor import dispatch_subagents_edges, subagent_worker_node, supervisor_node
from app.agent.verdict import verdict_agent_node


@lru_cache(maxsize=1)
def get_research_graph():
    """
    Compile the complete LangGraph workflow matching the handwritten architecture:
    START -> intent_collector (Intent + ReAct Centralized Data Snapshot)
          -> supervisor (Dynamic Sub-Agent Selection & Task Slicing)
          ==[Send Parallel Fan-Out]==> subagent_worker (Predefined Sub-Agents, Shared State, Isolated Context)
          -> quality_gate (Aggregation & Quality Check)
             |-- Not Passed --> Loop back to supervisor (Re-analysis)
             |-- Passed ------> bull_agent <==> bear_agent (Shared Initial Info, Multi-Round Debate)
                             -> verdict_agent (Final Judgment & Report Export)
                             -> END
    """
    builder = StateGraph(ResearchState)

    builder.add_node("intent_collector", intent_and_collect_node)
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("subagent_worker", subagent_worker_node)
    builder.add_node("quality_gate", quality_gate_node)
    builder.add_node("bull_agent", bull_agent_node)
    builder.add_node("bear_agent", bear_agent_node)
    builder.add_node("verdict_agent", verdict_agent_node)

    builder.add_edge(START, "intent_collector")
    builder.add_edge("intent_collector", "supervisor")

    # Dynamic parallel fan-out from Supervisor to selected predefined Sub-Agents
    builder.add_conditional_edges("supervisor", dispatch_subagents_edges, ["subagent_worker"])
    builder.add_edge("subagent_worker", "quality_gate")

    # Quality Gate loop-back on rejection or advance to Bull/Bear debate on approval
    builder.add_conditional_edges(
        "quality_gate",
        route_after_quality_gate,
        {
            "supervisor": "supervisor",
            "bull_agent": "bull_agent",
        },
    )

    # Interactive Bull <==> Bear multi-round debate cycle
    builder.add_edge("bull_agent", "bear_agent")
    builder.add_conditional_edges(
        "bear_agent",
        route_after_bear,
        {
            "bull_agent": "bull_agent",
            "verdict_agent": "verdict_agent",
        },
    )

    builder.add_edge("verdict_agent", END)
    return builder.compile()
