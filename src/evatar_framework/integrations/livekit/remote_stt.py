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

from ...providers.adapters.streaming_asr import (
    StreamingASREventType,
    decode_event,
    encode_command,
)


class RemoteStreamingSTT(stt.STT[Any]):
    def __init__(
        self,
        *,
        websocket_url: str,
        model: str,
        sample_rate: int = 16000,
        api_key: str | None = None,
    ) -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(
                streaming=True, interim_results=True, offline_recognize=False
            )
        )
        self._websocket_url = websocket_url
        self._model = model
        self._sample_rate = sample_rate
        self._api_key = api_key

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return "remote-streaming-asr"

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
            raise APIConnectionError("remote streaming ASR returned no final transcript")
        return final

    def stream(
        self,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> stt.RecognizeStream:
        selected = str(language) if isinstance(language, str) else "zh"
        return _RemoteRecognizeStream(
            stt_instance=self,
            websocket_url=self._websocket_url,
            language=selected,
            sample_rate=self._sample_rate,
            api_key=self._api_key,
            conn_options=conn_options,
        )


class _RemoteRecognizeStream(stt.RecognizeStream):
    def __init__(
        self,
        *,
        stt_instance: RemoteStreamingSTT,
        websocket_url: str,
        language: str,
        sample_rate: int,
        api_key: str | None,
        conn_options: APIConnectOptions,
    ) -> None:
        super().__init__(stt=stt_instance, conn_options=conn_options, sample_rate=sample_rate)
        self._websocket_url = websocket_url
        self._language = LanguageCode(language)
        self._sample_rate = sample_rate
        self._api_key = api_key
        self._model = stt_instance.model

    async def _run(self) -> None:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else None
        try:
            async with connect(
                self._websocket_url,
                additional_headers=headers,
                open_timeout=self._conn_options.timeout,
                close_timeout=self._conn_options.timeout,
                max_size=1024 * 1024,
            ) as websocket:
                await websocket.send(
                    encode_command(
                        "start",
                        model=self._model_name(),
                        sample_rate=self._sample_rate,
                        channels=1,
                        encoding="pcm_s16le",
                        language=str(self._language),
                    )
                )
                ready = decode_event(_text(await websocket.recv()))
                if ready.type is not StreamingASREventType.READY:
                    raise APIConnectionError("remote streaming ASR did not become ready")
                receive_task = asyncio.create_task(
                    _receive_events(websocket, self._event_ch, self._language)
                )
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
            raise APIConnectionError(f"remote streaming ASR connection failed: {exc}") from exc

    def _model_name(self) -> str:
        return self._model


def _text(message: str | bytes) -> str:
    if not isinstance(message, str):
        raise APIConnectionError("remote streaming ASR returned a binary control message")
    return message


async def _receive_events(websocket: Any, channel: Any, language: LanguageCode) -> None:
    async for raw in websocket:
        event = decode_event(_text(raw))
        if event.type is StreamingASREventType.ERROR:
            raise APIConnectionError(event.message or "remote streaming ASR failed")
        if (
            event.type not in {StreamingASREventType.PARTIAL, StreamingASREventType.FINAL}
            or not event.text
        ):
            continue
        kind = (
            stt.SpeechEventType.INTERIM_TRANSCRIPT
            if event.type is StreamingASREventType.PARTIAL
            else stt.SpeechEventType.FINAL_TRANSCRIPT
        )
        channel.send_nowait(
            stt.SpeechEvent(
                type=kind,
                request_id=event.request_id,
                alternatives=[stt.SpeechData(language=language, text=event.text)],
            )
        )
