import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from livekit import rtc

from evatar_framework.core.config import Settings
from evatar_framework.integrations.native_audio.client import ApplianceAudioParticipant
from evatar_framework.integrations.native_audio.signals import (
    NativeSignal,
    NativeSignalKind,
    encode_native_signal,
)


class FakeGateway:
    def __init__(self, stream_epoch: int) -> None:
        self.stream_epoch = stream_epoch
        self.operations: list[tuple[str, int]] = []

    async def cancel_playback(self, stream_epoch: int) -> None:
        self.operations.append(("cancel", stream_epoch))

    async def start_playback(self, stream_epoch: int) -> None:
        self.operations.append(("start", stream_epoch))

    async def stop_playback(self, stream_epoch: int) -> None:
        self.operations.append(("stop", stream_epoch))


def build_participant(gateway: FakeGateway, *, agent_identity: str | None = None) -> Any:
    participant = object.__new__(ApplianceAudioParticipant)
    participant._settings = Settings(native_agent_identity=agent_identity)
    participant._gateway = gateway
    participant._tasks = set()
    participant._awake = True
    return participant


def packet(
    signal: NativeSignal,
    *,
    identity: str = "agent",
    kind: rtc.ParticipantKind.ValueType = rtc.ParticipantKind.PARTICIPANT_KIND_AGENT,
) -> SimpleNamespace:
    return SimpleNamespace(
        topic="evatar.framework.audio.control",
        data=encode_native_signal(signal).encode(),
        participant=SimpleNamespace(identity=identity, kind=kind),
    )


@pytest.mark.asyncio
async def test_native_control_accepts_current_epoch_from_agent() -> None:
    gateway = FakeGateway(stream_epoch=7)
    participant = build_participant(gateway)

    participant._on_data_received(packet(NativeSignal(NativeSignalKind.INTERRUPTED, 7)))
    await asyncio.sleep(0)

    assert gateway.operations == [("cancel", 7)]


@pytest.mark.asyncio
async def test_native_control_rejects_non_agent_and_stale_epoch() -> None:
    gateway = FakeGateway(stream_epoch=7)
    participant = build_participant(gateway)

    participant._on_data_received(
        packet(
            NativeSignal(NativeSignalKind.INTERRUPTED, 7),
            kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD,
        )
    )
    participant._on_data_received(packet(NativeSignal(NativeSignalKind.INTERRUPTED, 6)))
    await asyncio.sleep(0)

    assert gateway.operations == []


@pytest.mark.asyncio
async def test_native_control_honors_configured_agent_identity() -> None:
    gateway = FakeGateway(stream_epoch=7)
    participant = build_participant(gateway, agent_identity="selected-agent")

    participant._on_data_received(
        packet(NativeSignal(NativeSignalKind.PLAYBACK_STARTED, 7), identity="other-agent")
    )
    participant._on_data_received(
        packet(NativeSignal(NativeSignalKind.PLAYBACK_STARTED, 7), identity="selected-agent")
    )
    await asyncio.sleep(0)

    assert gateway.operations == [("start", 7)]
