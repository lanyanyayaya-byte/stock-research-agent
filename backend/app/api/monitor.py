from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm_gateway import get_model_gateway
from app.database import get_db
from app.services.monitor import get_monitor_overview, get_trace_waterfall, list_traces

router = APIRouter(prefix="/api/monitor", tags=["monitor"])


class FaultDrillRequest(BaseModel):
    simulate_primary_failure: bool


@router.get("/overview")
async def monitor_overview(db: AsyncSession = Depends(get_db)):
    return await get_monitor_overview(db)


@router.get("/traces")
async def monitor_traces(db: AsyncSession = Depends(get_db)):
    return {"traces": await list_traces(db)}


@router.get("/traces/{trace_id}")
async def monitor_trace_detail(trace_id: str, db: AsyncSession = Depends(get_db)):
    wf = await get_trace_waterfall(db, trace_id)
    if wf is None:
        raise HTTPException(status_code=404, detail="未找到该 Trace 记录")
    return wf


@router.post("/fault-drill")
async def toggle_fault_drill(req: FaultDrillRequest):
    gw = get_model_gateway()
    gw.simulate_primary_failure = req.simulate_primary_failure
    return {"ok": True, "gateway": gw.get_health_snapshot()}
