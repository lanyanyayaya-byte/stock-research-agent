from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.research import ResearchCreateRequest
from app.services.events import event_bus
from app.services.research import create_session_record, execute_research_workflow

router = APIRouter(prefix="/api/research", tags=["research"])


@router.post("/stream")
async def start_research_stream(req: ResearchCreateRequest, db: AsyncSession = Depends(get_db)):
    sess = await create_session_record(db, req)
    session_id = sess.id
    queue = event_bus.subscribe(session_id)

    task = asyncio.create_task(execute_research_workflow(session_id, req))

    async def event_generator():
        try:
            init_evt = {
                "event": "session_created",
                "session_id": session_id,
                "data": {
                    "id": session_id,
                    "query": sess.query,
                    "horizon": sess.horizon,
                    "analysis_focus": sess.analysis_focus,
                    "debate_rounds": sess.debate_rounds,
                    "status": "running",
                },
            }
            yield f"data: {json.dumps(init_evt, ensure_ascii=False)}\n\n"

            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=12.0)
                    yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                    if evt["event"] in ("research_completed", "research_error", "research_cancelled"):
                        break
                except asyncio.TimeoutError:
                    if task.done():
                        break
                    yield ": keep-alive\n\n"
        finally:
            event_bus.unsubscribe(session_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{session_id}/cancel")
async def cancel_research(session_id: str):
    event_bus.cancel(session_id)
    return {"ok": True, "session_id": session_id}
