from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum

from ...core.errors import AudioContractError

STREAMING_ASR_PROTOCOL_VERSION = 1


class StreamingASREventType(str, Enum):
    READY = "ready"
    PARTIAL = "partial"
    FINAL = "final"
    ERROR = "error"


@dataclass(frozen=True)
class StreamingASREvent:
    type: StreamingASREventType
    request_id: str
    text: str = ""
    message: str = ""


def encode_command(command: str, **fields: object) -> str:
    return json.dumps({"version": STREAMING_ASR_PROTOCOL_VERSION, "command": command, **fields})


def decode_event(payload: str) -> StreamingASREvent:
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise AudioContractError("streaming ASR returned invalid JSON") from exc
    if not isinstance(value, dict) or value.get("version") != STREAMING_ASR_PROTOCOL_VERSION:
        raise AudioContractError("streaming ASR protocol version mismatch")
    raw_kind = value.get("type")
    if not isinstance(raw_kind, str):
        raise AudioContractError("streaming ASR returned an unknown event")
    try:
        kind = StreamingASREventType(raw_kind)
    except ValueError as exc:
        raise AudioContractError("streaming ASR returned an unknown event") from exc
    request_id = value.get("request_id", "")
    text = value.get("text", "")
    message = value.get("message", "")
    if not all(isinstance(item, str) for item in (request_id, text, message)):
        raise AudioContractError("streaming ASR event fields must be strings")
    if kind is not StreamingASREventType.ERROR and not request_id:
        raise AudioContractError("streaming ASR event is missing request_id")
    return StreamingASREvent(kind, request_id, text, message)
