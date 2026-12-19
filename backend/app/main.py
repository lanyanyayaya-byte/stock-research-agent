from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import monitor, reports, research, sessions
from app.config import get_settings
from app.core.exceptions import StockAgentError
from app.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    s = get_settings()
    if s.langchain_tracing_v2 and s.langchain_api_key:
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_ENDPOINT"] = s.langchain_endpoint
        os.environ["LANGCHAIN_API_KEY"] = s.langchain_api_key
        os.environ["LANGCHAIN_PROJECT"] = s.langchain_project
    await init_db()
    yield


app = FastAPI(
    title="Signal · 多智能体股票短中期投研系统 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(StockAgentError)
async def handle_domain_error(_req: Request, exc: StockAgentError):
    return JSONResponse(status_code=400, content={"error": str(exc), "type": exc.__class__.__name__})


@app.get("/api/health")
async def health_check():
    return {"status": "ok", "service": "stock-research-agent"}


app.include_router(research.router)
app.include_router(sessions.router)
app.include_router(reports.router)
app.include_router(monitor.router)
