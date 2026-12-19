from __future__ import annotations

from typing import Annotated, Any, TypedDict


def merge_dict_reducer(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    """LangGraph parallel fan-in reducer: safely merges isolated Sub-Agent outputs into shared ResearchState."""
    merged = dict(left or {})
    if right:
        merged.update(right)
    return merged


def append_list_reducer(left: list[dict[str, Any]] | None, right: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    base = list(left or [])
    if right:
        base.extend(right)
    return base


class SubAgentWorkerInput(TypedDict):
    """Isolated payload dispatched via LangGraph Send('subagent_worker', payload)."""

    session_id: str
    horizon: str
    attempt_round: int
    agent_id: str
    task_instruction: str
    assigned_evidence_ids: list[str]
    evidence_snapshot: dict[str, Any]


class ResearchState(TypedDict, total=False):
    # Input & Session metadata
    session_id: str
    trace_id: str
    user_query: str
    horizon: str  # "1w" | "1m"
    analysis_focus: str  # "comprehensive" | "technical" | "fundamental"
    debate_rounds: int

    # STEP 01: Intent & Centralized ReAct Data Snapshot
    symbol: str
    stock_name: str
    market_label: str
    core_question: str
    evidence_snapshot: dict[str, Any]  # serialized EvidenceSnapshot

    # STEP 02 & 03: Supervisor dynamic assignments & shared-state parallel outputs
    supervisor_rationale: str
    active_assignments: list[dict[str, Any]]
    analyst_reports: Annotated[dict[str, dict[str, Any]], merge_dict_reducer]
    subagent_run_logs: Annotated[list[dict[str, Any]], append_list_reducer]

    # STEP 04: Aggregation & Quality Gate Loop
    reanalysis_count: int
    quality_passed: bool
    review_feedback: str
    retry_agent_ids: list[str]
    quality_review_logs: list[dict[str, Any]]
    verified_dossier: str

    # STEP 05: Bull <==> Bear Interactive Debate
    current_debate_round: int
    bull_history: list[dict[str, Any]]
    bear_history: list[dict[str, Any]]
    debate_transcript: list[dict[str, Any]]

    # STEP 06: Final Adjudication Verdict
    final_verdict: dict[str, Any]
