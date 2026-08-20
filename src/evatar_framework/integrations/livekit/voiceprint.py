"""STT wrapper that identifies the current speaker without touching AgentSession."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import TracebackType
from typing import Any, Self


def _is_final(event: Any) -> bool:
    event_type = getattr(event, "type", None)
    value = str(getattr(event_type, "value", event_type)).lower()
    return "final" in value


class VoiceprintSTT:
    """Delegate STT and accumulate each turn's PCM for ECAPA identification.

    Identification runs after the final transcript is forwarded, so it never
    delays ASR. The result is pushed through ``on_identified`` for the session
    event projector; no identity is injected into the LLM conversation.
    """

    def __init__(
        self,
        *,
        stt: Any,
        embed_provider: Any,
        store: Any | None,
        tracker: Any | None,
        threshold: float,
        on_identified: Callable[[str, float, str], None],
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        self.stt = stt
        self.embed_provider = embed_provider
        self.store = store
        self.tracker = tracker
        self.threshold = threshold
        self.on_identified = on_identified
        self.on_error = on_error

    @property
    def model(self) -> str:
        return getattr(self.stt, "model", "voiceprint")

    @property
    def provider_name(self) -> str:
        return getattr(self.stt, "provider", "voiceprint")

    @property
    def capabilities(self) -> Any:
        return self.stt.capabilities

    @property
    def provider(self) -> str:
        return getattr(self.stt, "provider", "voiceprint")

    @property
    def label(self) -> str:
        return getattr(self.stt, "label", None) or getattr(
            self.stt, "_label", type(self).__name__
        )

    def set_speech_active(self, active: bool) -> None:
        method = getattr(self.stt, "set_speech_active", None)
        if callable(method):
            method(active)

    def stream(self, **kwargs: Any) -> _VoiceprintStream:
        return _VoiceprintStream(inner=self.stt.stream(**kwargs), owner=self)

    async def _identify(self, pcm: bytes, sample_rate: int) -> None:
        try:
            embedding = await asyncio.to_thread(self.embed_provider.embed, pcm, sample_rate)
            if self.store is not None:
                registered = await asyncio.to_thread(
                    self.store.match, embedding, self.threshold
                )
                if getattr(registered, "user_id", None) is not None:
                    self.on_identified(registered.user_id, float(registered.score), "registered")
                    return
            if self.tracker is not None:
                session_match = await asyncio.to_thread(self.tracker.identify, embedding)
                speaker_id = getattr(session_match, "anonymous_id", None)
                if speaker_id:
                    self.on_identified(speaker_id, float(session_match.score), "session")
        except Exception as exc:  # noqa: BLE001 - identification must not break ASR
            if self.on_error is not None:
                self.on_error(exc)


class _VoiceprintStream:
    def __init__(self, *, inner: Any, owner: VoiceprintSTT) -> None:
        self._inner = inner
        self._owner = owner
        self._frames: list[bytes] = []
        self._sample_rate = 16000

    def push_frame(self, frame: Any) -> None:
        data = getattr(frame, "data", None)
        if isinstance(data, (bytes, memoryview)):
            self._frames.append(bytes(data))
        rate = getattr(frame, "sample_rate", None)
        if isinstance(rate, int) and rate > 0:
            self._sample_rate = rate
        self._inner.push_frame(frame)

    def end_input(self) -> None:
        self._inner.end_input()

    def __aiter__(self) -> Any:
        return self._iterate()

    async def __aenter__(self) -> Self:
        enter = getattr(self._inner, "__aenter__", None)
        if callable(enter):
            await enter()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        exit_method = getattr(self._inner, "__aexit__", None)
        if callable(exit_method):
            await exit_method(exc_type, exc, traceback)
        else:
            await self.aclose()

    async def _iterate(self) -> Any:
        async for event in self._inner:
            if _is_final(event) and self._frames:
                pcm = b"".join(self._frames)
                sample_rate = self._sample_rate
                self._frames = []
                if pcm:
                    asyncio.create_task(
                        self._owner._identify(pcm, sample_rate),
                        name="voiceprint-identify",
                    )
            yield event

    async def aclose(self) -> None:
        close = getattr(self._inner, "aclose", None)
        if callable(close):
            await close()
