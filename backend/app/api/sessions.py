from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.subagents.registry import get_subagent_pool_catalog
from app.database import get_db
from app.services.research import (
    delete_research_session,
    get_research_session_detail,
    list_research_sessions,
)

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.get("/subagents-pool")
async def list_predefined_subagents():
    return {"pool": get_subagent_pool_catalog()}


@router.get("")
async def get_sessions(db: AsyncSession = Depends(get_db)):
    items = await list_research_sessions(db)
    return {"sessions": items}


@router.get("/{session_id}")
async def get_session(session_id: str, db: AsyncSession = Depends(get_db)):
    detail = await get_research_session_detail(db, session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="未找到该研究会话")
    return detail


@router.get("/{session_id}/snapshot")
async def get_session_snapshot(session_id: str, db: AsyncSession = Depends(get_db)):
    detail = await get_research_session_detail(db, session_id)
    if detail is None or detail.get("snapshot") is None:
        raise HTTPException(status_code=404, detail="未找到该会话的数据证据快照")
    return detail["snapshot"]


@router.get("/{session_id}/subagents/{agent_id}")
async def inspect_subagent_run(session_id: str, agent_id: str, db: AsyncSession = Depends(get_db)):
    detail = await get_research_session_detail(db, session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="未找到该研究会话")
    matches = [r for r in detail.get("subagent_runs", []) if r["agent_id"] == agent_id]
    if not matches:
        raise HTTPException(status_code=404, detail=f"该会话未激活子 Agent '{agent_id}'")
    return matches[-1]


@router.delete("/{session_id}")
async def remove_session(session_id: str, db: AsyncSession = Depends(get_db)):
    deleted = await delete_research_session(db, session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="未找到该研究会话")
    return {"ok": True}
