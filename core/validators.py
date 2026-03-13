"""
Input validation helpers shared across all tools.
"""

from pathlib import Path
from core.logger import log


def validate_file(path: str, allowed_exts: set) -> Path:
    """Validate a file exists and has an allowed extension. Returns Path."""
    log.debug(f"Validating file: {path}")
    p = Path(path)
    if not p.exists():
        log.error(f"File not found: {path}")
        raise FileNotFoundError(f"File not found: {path}")
    if p.suffix.lower() not in allowed_exts:
        log.error(f"Unsupported format '{p.suffix}' for {path}")
        raise ValueError(f"Unsupported format '{p.suffix}'. Allowed: {allowed_exts}")
    log.debug(f"File valid: {path} ({p.stat().st_size / 1024 / 1024:.1f} MB)")
    return p


def validate_output_dir(path: str) -> None:
    """Ensure the output file's parent directory exists."""
    parent = Path(path).parent
    if not parent.exists():
        raise ValueError(f"Output directory does not exist: {parent}")
