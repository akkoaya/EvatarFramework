import pytest

from evatar.errors import AudioContractError
from evatar.native_signals import (
    NativeSignal,
    NativeSignalKind,
    decode_native_signal,
    encode_native_signal,
)


def test_native_signal_round_trip() -> None:
    signal = NativeSignal(NativeSignalKind.PLAYBACK_CANCEL, 8)
    assert decode_native_signal(encode_native_signal(signal).encode()) == signal


def test_native_signal_rejects_unknown_kind_and_version() -> None:
    with pytest.raises(AudioContractError):
        decode_native_signal(b'{"version":1,"kind":"session_sleep","stream_epoch":0}')
    with pytest.raises(AudioContractError):
        decode_native_signal(b'{"version":2,"kind":"other","stream_epoch":0}')


def test_native_signal_rejects_boolean_epoch() -> None:
    with pytest.raises(AudioContractError):
        decode_native_signal(b'{"version":2,"kind":"session_sleep","stream_epoch":true}')
    with pytest.raises(AudioContractError):
        encode_native_signal(NativeSignal(NativeSignalKind.SESSION_SLEEP, True))
