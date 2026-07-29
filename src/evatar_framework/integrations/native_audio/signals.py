import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ...core.errors import AudioContractError
from ._protocol import NATIVE_PROTOCOL_VERSION


class NativeSignalKind(StrEnum):
    WAKE_DETECTED = "wake_detected"
    SESSION_AWAKE = "session_awake"
    SESSION_SLEEP = "session_sleep"
    PLAYBACK_STARTED = "playback_started"
    PLAYBACK_STOPPED = "playback_stopped"
    PLAYBACK_CANCEL = "playback_cancel"
    INTERRUPTED = "interrupted"
    GATEWAY_DEGRADED = "gateway_degraded"
    GATEWAY_READY = "gateway_ready"


@dataclass(frozen=True, slots=True)
class NativeSignal:
    kind: NativeSignalKind
    stream_epoch: int


def encode_native_signal(signal: NativeSignal) -> str:
    if type(signal.stream_epoch) is not int or signal.stream_epoch < 0:
        raise AudioContractError("native signal epoch must be non-negative")
    return json.dumps(
        {
            "version": NATIVE_PROTOCOL_VERSION,
            "kind": signal.kind,
            "stream_epoch": signal.stream_epoch,
        },
        separators=(",", ":"),
    )


def decode_native_signal(payload: bytes) -> NativeSignal:
    try:
        value: Any = json.loads(payload)
        if not isinstance(value, dict) or value.get("version") != NATIVE_PROTOCOL_VERSION:
            raise ValueError("version")
        kind = NativeSignalKind(value["kind"])
        epoch = value["stream_epoch"]
        if type(epoch) is not int or epoch < 0:
            raise ValueError("epoch")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AudioContractError("invalid native LiveKit signal") from exc
    return NativeSignal(kind, epoch)
