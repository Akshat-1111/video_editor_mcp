"""
Centralised logging — call setup_logger() once at startup.
Never add StreamHandler: stdout is reserved for MCP JSON-RPC.
"""

import logging
from config.settings import LOG_FILE


def setup_logger() -> logging.Logger:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            # ⚠️  NO StreamHandler — stdout is MCP protocol
        ]
    )
    logger = logging.getLogger("video_editor_mcp")
    logger.info("=" * 60)
    logger.info("Video Editor MCP Server starting up")
    logger.info(f"Log file: {LOG_FILE}")
    return logger


log = setup_logger()
