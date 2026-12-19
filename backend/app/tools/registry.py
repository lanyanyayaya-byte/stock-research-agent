from __future__ import annotations

from typing import Any

from app.tools.executor import RegisteredTool
from app.tools.stock_tools import STOCK_COLLECTION_TOOLS


def get_openai_tool_schemas(caller_node: str) -> list[dict[str, Any]]:
    """Return OpenAI-compatible function schemas ONLY for STEP 01 'intent_collector'; [] for all downstream nodes."""
    if caller_node != "intent_collector":
        return []
    schemas: list[dict[str, Any]] = []
    for tool in STOCK_COLLECTION_TOOLS.values():
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.args_schema.model_json_schema(),
                },
            }
        )
    return schemas


def get_registered_tool(name: str) -> RegisteredTool | None:
    return STOCK_COLLECTION_TOOLS.get(name)
