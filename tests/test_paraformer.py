import json
from dataclasses import dataclass

import numpy as np
import pytest
from fastapi.testclient import TestClient
from livekit import rtc
from livekit.agents import stt
from websockets.asyncio.server import serve

from evatar_framework.core.errors import AudioContractError
from evatar_framework.providers.asr.paraformer_engine import ParaformerEngine
from evatar_framework.providers.asr.paraformer_stt import StreamingParaformerSTT
from evatar_framework.providers.asr.protocol import ASREventType, decode_event, encode_command
from evatar_framework.workers.paraformer import create_app


@dataclass
class _FakeStream:
    pending: bool = False
    finished: bool = False
    text: str = ""

    def accept_waveform(self, sample_rate: int, samples: np.ndarray) -> None:
        assert sample_rate == 16000
        if np.any(samples):
            self.text = "你好 LiveKit"
        self.pending = True

    def input_finished(self) -> None:
        self.finished = True


class _FakeRecognizer:
    def create_stream(self) -> _FakeStream:
        return _FakeStream()

    def is_ready(self, stream: _FakeStream) -> bool:
        return stream.pending

    def decode_stream(self, stream: _FakeStream) -> None:
        stream.pending = False

    def get_result(self, stream: _FakeStream) -> str:
        return stream.text

    def is_endpoint(self, stream: _FakeStream) -> bool:
        return False

    def reset(self, stream: _FakeStream) -> bool:
        stream.text = ""
        return True


def test_paraformer_session_emits_changed_partial_then_final() -> None:
    session = ParaformerEngine(_FakeRecognizer()).create_session(16000)
    request_id = session.request_id
    pcm = np.full(1600, 1000, dtype="<i2").tobytes()

    partial = session.accept_pcm16(pcm)
    assert [(item.text, item.final) for item in partial] == [("你好 LiveKit", False)]
    assert session.accept_pcm16(pcm) == []

    final = session.flush()
    assert [(item.request_id, item.text, item.final) for item in final] == [
        (request_id, "你好 LiveKit", True)
    ]
    assert session.request_id != request_id


def test_paraformer_rejects_wrong_sample_rate_and_odd_pcm() -> None:
    engine = ParaformerEngine(_FakeRecognizer())
    with pytest.raises(ValueError, match="expects 16000"):
        engine.create_session(48000)
    with pytest.raises(ValueError, match="even"):
        engine.create_session(16000).accept_pcm16(b"x")


def test_asr_protocol_rejects_unknown_version() -> None:
    with pytest.raises(AudioContractError, match="version"):
        decode_event(json.dumps({"version": 2, "type": "partial"}))


def test_worker_streams_partial_and_final() -> None:
    app = create_app(ParaformerEngine(_FakeRecognizer()))
    with TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ready"
        with client.websocket_connect("/v1/audio/transcriptions/stream") as websocket:
            websocket.send_text(encode_command("start", sample_rate=16000))
            ready = decode_event(websocket.receive_text())
            assert ready.type is ASREventType.READY
            websocket.send_bytes(np.full(1600, 1000, dtype="<i2").tobytes())
            partial = decode_event(websocket.receive_text())
            assert partial.type is ASREventType.PARTIAL
            websocket.send_text(encode_command("flush"))
            final = decode_event(websocket.receive_text())
            assert final.type is ASREventType.FINAL
            assert final.request_id == partial.request_id


@pytest.mark.asyncio
async def test_livekit_adapter_maps_worker_partial_and_final() -> None:
    async def handler(websocket: object) -> None:
        socket = websocket
        await socket.recv()
        await socket.send(json.dumps({
            "version": 1, "type": "ready", "request_id": "request-1", "text": ""
        }))
        async for message in socket:
            if isinstance(message, bytes):
                await socket.send(json.dumps({
                    "version": 1,
                    "type": "partial",
                    "request_id": "request-1",
                    "text": "你好",
                }))
                continue
            command = json.loads(message)
            if command["command"] == "flush":
                await socket.send(json.dumps({
                    "version": 1,
                    "type": "final",
                    "request_id": "request-1",
                    "text": "你好 LiveKit",
                }))
            elif command["command"] == "end":
                return

    async with serve(handler, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        adapter = StreamingParaformerSTT(
            websocket_url=f"ws://127.0.0.1:{port}",
            model="test",
        )
        stream = adapter.stream()
        stream.push_frame(rtc.AudioFrame(
            data=np.full(1600, 1000, dtype="<i2").tobytes(),
            sample_rate=16000,
            num_channels=1,
            samples_per_channel=1600,
        ))
        stream.end_input()
        events = [event async for event in stream]

    assert [event.type for event in events] == [
        stt.SpeechEventType.INTERIM_TRANSCRIPT,
        stt.SpeechEventType.FINAL_TRANSCRIPT,
    ]
    assert events[-1].alternatives[0].text == "你好 LiveKit"
