import json
import logging
import sys
from contextvars import ContextVar
from typing import Any, ClassVar

session_id_var: ContextVar[str | None] = ContextVar("session_id", default=None)


class RedactingFormatter(logging.Formatter):
    """Keep logs useful without accidentally persisting audio or full transcripts."""

    sensitive_keys: ClassVar[set[str]] = {"audio", "pcm", "transcript", "text", "token", "api_key", "api_secret"}

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        session_id = session_id_var.get()
        if session_id:
            fields["session_id"] = session_id
        extra = getattr(record, "fields", {})
        if isinstance(extra, dict):
            fields.update({k: "[REDACTED]" if k in self.sensitive_keys else v for k, v in extra.items()})
        return json.dumps(fields, ensure_ascii=True, default=str)


def configure_logging(level: str = "INFO", *, json_output: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactingFormatter() if json_output else logging.Formatter("%(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())


def log_fields(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    logger.log(level, message, extra={"fields": fields})
