from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum

from ...core.errors import AudioContractError

ASR_PROTOCOL_VERSION = 1


class ASREventType(StrEnum):
    READY = "ready"
    PARTIAL = "partial"
    FINAL = "final"
    ERROR = "error"


@dataclass(frozen=True)
class ASREvent:
    type: ASREventType
    request_id: str
    text: str = ""
    message: str = ""


def encode_command(command: str, **fields: object) -> str:
    return json.dumps({"version": ASR_PROTOCOL_VERSION, "command": command, **fields})


def decode_event(payload: str) -> ASREvent:
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise AudioContractError("ASR worker returned invalid JSON") from exc
    if not isinstance(value, dict) or value.get("version") != ASR_PROTOCOL_VERSION:
        raise AudioContractError("ASR worker protocol version mismatch")
    raw_kind = value.get("type")
    if not isinstance(raw_kind, str):
        raise AudioContractError("ASR worker returned an unknown event")
    try:
        kind = ASREventType(raw_kind)
    except (TypeError, ValueError) as exc:
        raise AudioContractError("ASR worker returned an unknown event") from exc
    request_id = value.get("request_id", "")
    text = value.get("text", "")
    message = value.get("message", "")
    if not all(isinstance(item, str) for item in (request_id, text, message)):
        raise AudioContractError("ASR worker event fields must be strings")
    if kind is not ASREventType.ERROR and not request_id:
        raise AudioContractError("ASR worker event is missing request_id")
    return ASREvent(kind, request_id, text, message)
