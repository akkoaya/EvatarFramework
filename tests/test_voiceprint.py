import asyncio
from types import SimpleNamespace, TracebackType
from typing import Any, Self

import numpy as np

from evatar_framework.core.events import AgentSessionEventProjector, EventKind
from evatar_framework.integrations.livekit.voiceprint import VoiceprintSTT
from evatar_framework.providers.speaker.store import SpeakerMatch


class FakeProvider:
    def embed(self, pcm16: bytes, sample_rate: int) -> np.ndarray[Any, Any]:
        return np.ones(192, dtype=np.float32)


class FakeStore:
    def __init__(self, match: SpeakerMatch | None) -> None:
        self._match = match

    def match(self, embedding: Any, threshold: float) -> SpeakerMatch:
        return self._match or SpeakerMatch(None, 0.0)


class FakeTracker:
    def __init__(self, match: SpeakerMatch) -> None:
        self._match = match

    def identify(self, embedding: Any) -> SpeakerMatch:
        return self._match


class FakeStream:
    def __init__(self, events: list[Any]) -> None:
        self._events = list(events)

    def push_frame(self, frame: Any) -> None:
        pass

    def end_input(self) -> None:
        pass

    def __aiter__(self) -> Any:
        return self._iterate()

    async def _iterate(self) -> Any:
        for event in self._events:
            yield event

    async def aclose(self) -> None:
        pass

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()


class FakeSTT:
    def __init__(self, events: list[Any]) -> None:
        self._events = events
        self.active: bool | None = None
        self.capabilities = SimpleNamespace(aligned_transcript=True)
        self.provider = "fake"
        self._label = "fake-stt"

    def stream(self, **kwargs: Any) -> FakeStream:
        return FakeStream(self._events)

    def set_speech_active(self, active: bool) -> None:
        self.active = active


def _final_event() -> SimpleNamespace:
    return SimpleNamespace(
        type="final_transcript",
        request_id="req-1",
        alternatives=[SimpleNamespace(text="你好")],
    )


async def _run(store: FakeStore | None, tracker: FakeTracker | None) -> list[tuple[str, float, str]]:
    calls: list[tuple[str, float, str]] = []
    stt = VoiceprintSTT(
        stt=FakeSTT([_final_event()]),
        embed_provider=FakeProvider(),
        store=store,
        tracker=tracker,
        threshold=0.65,
        on_identified=lambda speaker_id, score, source: calls.append(
            (speaker_id, score, source)
        ),
    )
    stream = stt.stream()
    stream.push_frame(SimpleNamespace(data=bytes(320), sample_rate=16000))
    stream.end_input()
    collected = [event async for event in stream]
    await asyncio.sleep(0.05)
    await stream.aclose()
    assert len(collected) == 1
    return calls


def test_voiceprint_identifies_registered_speaker() -> None:
    calls = asyncio.run(
        _run(FakeStore(SpeakerMatch("alice", 0.91)), tracker=None)
    )
    assert calls == [("alice", 0.91, "registered")]


def test_voiceprint_falls_back_to_session_guest_label() -> None:
    calls = asyncio.run(
        _run(FakeStore(SpeakerMatch(None, 0.3)), FakeTracker(SpeakerMatch(None, 0.8, "guest-1")))
    )
    assert calls == [("guest-1", 0.8, "session")]


def test_voiceprint_delegates_vad_state() -> None:
    inner = FakeSTT([_final_event()])
    stt = VoiceprintSTT(
        stt=inner,
        embed_provider=FakeProvider(),
        store=None,
        tracker=None,
        threshold=0.65,
        on_identified=lambda *_args: None,
    )
    stt.set_speech_active(True)
    assert inner.active is True


def test_voiceprint_exposes_livekit_stt_attributes() -> None:
    inner = FakeSTT([_final_event()])
    stt = VoiceprintSTT(
        stt=inner,
        embed_provider=FakeProvider(),
        store=None,
        tracker=None,
        threshold=0.65,
        on_identified=lambda *_args: None,
    )
    assert stt.capabilities.aligned_transcript is True
    assert stt.provider == "fake"
    assert stt.label == "fake-stt"


def test_voiceprint_stream_supports_async_context_manager() -> None:
    stt = VoiceprintSTT(
        stt=FakeSTT([_final_event()]),
        embed_provider=FakeProvider(),
        store=None,
        tracker=None,
        threshold=0.65,
        on_identified=lambda *_args: None,
    )

    async def run() -> list[Any]:
        events: list[Any] = []
        async with stt.stream() as stream:
            async for event in stream:
                events.append(event)
        return events

    assert len(asyncio.run(run())) == 1


def test_speaker_identified_event_projection() -> None:
    projector = AgentSessionEventProjector("room-1")
    event = projector.speaker_identified(
        speaker_id="alice",
        score=0.91,
        source="registered",
        correlation_id="corr-1",
    )
    assert event.kind is EventKind.SPEAKER
    assert event.name == "speaker_identified"
    assert event.payload["speaker_id"] == "alice"
    assert event.payload["score"] == 0.91
    assert event.payload["source"] == "registered"
    assert event.payload["correlation_id"] == "corr-1"
