"""Structured-ish logging setup (stdlib only in Phase 1)."""
import logging, sys
def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
