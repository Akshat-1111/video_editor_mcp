"""
Standardised JSON response helpers for all MCP tools.
"""

import json
from core.logger import log


def success(data: dict) -> str:
    log.info(f"Tool SUCCESS: {data.get('message', '')}")
    return json.dumps({"status": "success", **data}, indent=2)


def error(message: str) -> str:
    log.error(f"Tool ERROR: {message}")
    return json.dumps({"status": "error", "message": message}, indent=2)
