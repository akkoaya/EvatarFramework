"""Sanitized, best-effort session telemetry writer."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class SessionTelemetry:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voice-telemetry")

    def record(self, *, session_id: str, stage: str, outcome: str, **fields: Any) -> None:
        allowed = {"duration_ms", "correlation_id", "retry", "cancelled", "error_code", "oom", "reconnected"}
        record = {
            "timestamp": datetime.now(UTC).isoformat(),
            "session_id": session_id,
            "stage": stage,
            "outcome": outcome,
            **{key: value for key, value in fields.items() if key in allowed},
        }
        try:
            self._executor.submit(self._write, record)
        except RuntimeError:
            logger.debug("voice telemetry writer is closed")

    def _write(self, record: dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, separators=(",", ":")) + "\n")
        except OSError:
            logger.warning("failed to write voice telemetry", exc_info=True)

    def close(self) -> None:
        self._executor.shutdown(wait=True)
