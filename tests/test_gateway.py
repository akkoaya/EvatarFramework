import json

import pytest

from evatar_framework.core.audio import AudioFrame, AudioSource
from evatar_framework.core.errors import AudioContractError
from evatar_framework.integrations.native_audio.gateway import (
    ControlKind,
    ControlMessage,
    GatewayBridge,
    decode_control,
    encode_control,
)


def test_gateway_encodes_versioned_frame_payload() -> None:
    bridge = GatewayBridge()
    frame = AudioFrame.from_pcm(
        bytes(960), 7, AudioSource.RENDER_REFERENCE, stream_epoch=3, timestamp_ns=123, flags=5
    )
    payload = bridge.encode(frame)
    assert payload[:4] == b"EVAF"
    assert int.from_bytes(payload[4:6], "little") == 3
    assert len(payload) == 1008
    assert bridge.decode(payload) == frame


def test_gateway_rejects_version_and_length_mismatch() -> None:
    bridge = GatewayBridge()
    payload = bytearray(bridge.encode(AudioFrame.from_pcm(bytes(960), 0)))
    payload[4:6] = (99).to_bytes(2, "little")
    with pytest.raises(AudioContractError):
        bridge.decode(payload)
    with pytest.raises(AudioContractError):
        bridge.decode(bytes(payload[:20]))


def test_control_message_is_length_prefixed_and_validated() -> None:
    encoded = encode_control(ControlMessage(ControlKind.PLAYBACK_CANCEL, 9, {"reason": "barge_in"}))
    size = int.from_bytes(encoded[:4], "little")
    decoded = decode_control(encoded[4 : 4 + size])
    assert decoded.kind is ControlKind.PLAYBACK_CANCEL
    assert decoded.stream_epoch == 9
    bad = json.dumps({"version": 1, "kind": "wake", "stream_epoch": 0}).encode()
    with pytest.raises(AudioContractError):
        decode_control(bad)


def test_control_message_rejects_boolean_and_negative_epochs() -> None:
    with pytest.raises(AudioContractError):
        decode_control(b'{"version":3,"kind":"ready","stream_epoch":true}')
    with pytest.raises(AudioContractError):
        encode_control(ControlMessage(ControlKind.READY, -1, {}))
