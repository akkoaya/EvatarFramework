from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import Any

from livekit.agents import (
    DEFAULT_API_CONNECT_OPTIONS,
    APIConnectionError,
    APIConnectOptions,
    LanguageCode,
    stt,
)
from livekit.agents.types import NOT_GIVEN, NotGivenOr
from livekit.agents.utils import AudioBuffer
from websockets.asyncio.client import connect

from .asr_protocol import ASREventType, decode_event, encode_command


class StreamingParaformerSTT(stt.STT[Any]):
    def __init__(self, *, websocket_url: str, model: str, sample_rate: int = 16000) -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(
                streaming=True,
                interim_results=True,
                offline_recognize=False,
            )
        )
        self._websocket_url = websocket_url
        self._model = model
        self._sample_rate = sample_rate

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "sherpa-onnx"

    async def _recognize_impl(
        self,
        buffer: AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> stt.SpeechEvent:
        frames = buffer if isinstance(buffer, list) else [buffer]
        stream = self.stream(language=language, conn_options=conn_options)
        for frame in frames:
            stream.push_frame(frame)
        stream.end_input()
        final: stt.SpeechEvent | None = None
        async for event in stream:
            if event.type is stt.SpeechEventType.FINAL_TRANSCRIPT:
                final = event
        if final is None:
            raise APIConnectionError("Streaming Paraformer returned no final transcript")
        return final

    def stream(
        self,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> stt.RecognizeStream:
        selected = str(language) if isinstance(language, str) else "zh"
        return _ParaformerRecognizeStream(
            stt_instance=self,
            websocket_url=self._websocket_url,
            language=selected,
            sample_rate=self._sample_rate,
            conn_options=conn_options,
        )


class _ParaformerRecognizeStream(stt.RecognizeStream):
    def __init__(
        self,
        *,
        stt_instance: StreamingParaformerSTT,
        websocket_url: str,
        language: str,
        sample_rate: int,
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(stt=stt_instance, conn_options=conn_options, sample_rate=sample_rate)
        self._websocket_url = websocket_url
        self._language = LanguageCode(language)
        self._sample_rate = sample_rate

    async def _run(self) -> None:
        try:
            async with connect(
                self._websocket_url,
                open_timeout=self._conn_options.timeout,
                close_timeout=self._conn_options.timeout,
                max_size=1024 * 1024,
            ) as websocket:
                await websocket.send(
                    encode_command(
                        "start",
                        sample_rate=self._sample_rate,
                        channels=1,
                        encoding="pcm_s16le",
                        language=str(self._language),
                    )
                )
                ready = decode_event(cast_text(await websocket.recv()))
                if ready.type is not ASREventType.READY:
                    raise APIConnectionError("Streaming Paraformer did not become ready")

                receiver = _receive_events(websocket, self._event_ch, self._language)
                receive_task = asyncio.create_task(receiver)
                try:
                    async for item in self._input_ch:
                        if isinstance(item, self._FlushSentinel):
                            await websocket.send(encode_command("flush"))
                        else:
                            await websocket.send(bytes(item.data))
                    await websocket.send(encode_command("end"))
                    await receive_task
                finally:
                    if not receive_task.done():
                        receive_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await receive_task
        except APIConnectionError:
            raise
        except Exception as exc:
            raise APIConnectionError(f"Streaming Paraformer connection failed: {exc}") from exc


def cast_text(message: str | bytes) -> str:
    if not isinstance(message, str):
        raise APIConnectionError("Streaming Paraformer returned a binary control message")
    return message


async def _receive_events(websocket: Any, channel: Any, language: LanguageCode) -> None:
    async for raw in websocket:
        event = decode_event(cast_text(raw))
        if event.type is ASREventType.ERROR:
            raise APIConnectionError(event.message or "Streaming Paraformer worker failed")
        if event.type not in {ASREventType.PARTIAL, ASREventType.FINAL} or not event.text:
            continue
        event_type = (
            stt.SpeechEventType.INTERIM_TRANSCRIPT
            if event.type is ASREventType.PARTIAL
            else stt.SpeechEventType.FINAL_TRANSCRIPT
        )
        channel.send_nowait(
            stt.SpeechEvent(
                type=event_type,
                request_id=event.request_id,
                alternatives=[stt.SpeechData(language=language, text=event.text)],
            )
        )
