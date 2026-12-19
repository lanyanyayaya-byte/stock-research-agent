from __future__ import annotations

import json
import urllib.parse

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.exporter import render_standalone_html_report
from app.services.research import get_research_session_detail

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/{session_id}/export")
async def export_research_report(
    session_id: str,
    format: str = Query(default="md", pattern="^(md|html|json)$"),
    db: AsyncSession = Depends(get_db),
):
    detail = await get_research_session_detail(db, session_id)
    if detail is None or detail.get("verdict") is None:
        raise HTTPException(status_code=404, detail="该研究会话尚未生成最终裁决报告")

    sess = detail["session"]
    base_name = f"{sess.get('stock_name') or 'stock'}_{sess.get('symbol') or session_id}_{sess.get('horizon', '1w')}"
    encoded_name = urllib.parse.quote(base_name)

    if format == "json":
        body = json.dumps(detail, ensure_ascii=False, indent=2)
        return Response(
            content=body.encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}.json"},
        )

    md_text = detail.get("markdown_report", "")
    if format == "html":
        title = f"{sess.get('stock_name', '')} ({sess.get('symbol', '')}) · 趋势研究报告"
        html_body = render_standalone_html_report(title, md_text, detail)
        return Response(
            content=html_body.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}.html"},
        )

    return Response(
        content=md_text.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}.md"},
    )
