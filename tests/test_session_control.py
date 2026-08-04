import pytest

from evatar_framework.core.errors import EventContractError
from evatar_framework.core.session_control import (
    SessionControl,
    decode_session_control,
    encode_session_control,
)


def test_session_control_round_trip() -> None:
    encoded = encode_session_control(SessionControl("text", "  你好  "))
    assert decode_session_control(encoded) == SessionControl("text", "你好")


@pytest.mark.parametrize(
    "payload",
    [
        '{"version":2,"command":"interrupt"}',
        '{"version":1,"command":"unknown"}',
        '{"version":1,"command":"text","text":""}',
        '{"version":1,"command":"interrupt","text":"unexpected"}',
    ],
)
def test_session_control_rejects_invalid_payloads(payload: str) -> None:
    with pytest.raises(EventContractError):
        decode_session_control(payload)
