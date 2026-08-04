"""Versioned browser commands sent to a LiveKit AgentSession."""

import json
from dataclasses import dataclass
from typing import Final, Literal, cast

from .errors import EventContractError

SESSION_CONTROL_SCHEMA_VERSION: Final = 1
SessionControlKind = Literal["interrupt", "text", "end"]


@dataclass(frozen=True, slots=True)
class SessionControl:
    """A small transport-neutral command envelope for browser controls."""

    command: SessionControlKind
    text: str | None = None


def encode_session_control(control: SessionControl) -> str:
    payload: dict[str, object] = {
        "version": SESSION_CONTROL_SCHEMA_VERSION,
        "command": control.command,
    }
    if control.text is not None:
        payload["text"] = control.text
    return json.dumps(payload, separators=(",", ":"))


def decode_session_control(data: str | bytes) -> SessionControl:
    try:
        raw = json.loads(data)
        if not isinstance(raw, dict) or raw.get("version") != SESSION_CONTROL_SCHEMA_VERSION:
            raise ValueError("unsupported session control version")
        command = raw.get("command")
        if command not in {"interrupt", "text", "end"}:
            raise ValueError("unsupported session control command")
        text = raw.get("text")
        if command == "text":
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                raise ValueError("text command requires 1-4000 characters")
            text = text.strip()
        elif text is not None:
            raise ValueError("text is only valid for a text command")
        return SessionControl(command=cast(SessionControlKind, command), text=text)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise EventContractError(
            "invalid session control", details={"reason": str(exc)}
        ) from exc
