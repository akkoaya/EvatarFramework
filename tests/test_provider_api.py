import io
import json
import struct
import wave
from array import array
from pathlib import Path
from types import SimpleNamespace
from typing import Self

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("multipart")
from fastapi import FastAPI
from fastapi.testclient import TestClient

from evatar_framework.core.config import Settings
from evatar_framework.providers.adapters import ProviderRequestError
from evatar_framework.providers.contracts import HIDDEN_SECRET
from evatar_framework.runtime import provider_api
from evatar_framework.runtime.provider_api import create_provider_router


def test_provider_crud_dtos_masking_and_capabilities(tmp_path: Path) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    request = {
        "capability": "llm",
        "adapter": "openai-chat",
        "name": "Local chat",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "chat-model",
        "settings": {"temperature": 0.3},
        "secrets": {"api_key": "private-value"},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        schema = client.get("/api/providers/schema")
        assert schema.status_code == 200
        assert {item["id"] for item in schema.json()["adapters"]} >= {
            "cosyvoice2",
            "funasr-streaming",
            "openai-chat",
            "openai-speech",
            "openai-transcription",
            "remote-streaming-asr",
        }

        created = client.post("/api/providers", json=request)
        assert created.status_code == 201
        provider = created.json()
        provider_id = provider["id"]
        assert provider["adapter"] == "openai-chat"
        assert provider["secrets"] == {"api_key": {"configured": True, "masked": "********"}}
        assert "private-value" not in created.text
        assert client.get("/api/providers").json()["items"] == [provider]
        capability = next(
            item
            for item in client.get("/api/capabilities").json()["items"]
            if item["capability"] == "llm"
        )
        assert capability == {
            "capability": "llm",
            "configured": True,
            "default_provider_id": provider_id,
            "default_provider_name": "Local chat",
        }

        request.update({"name": "Renamed", "secrets": {"api_key": HIDDEN_SECRET}})
        updated = client.put(f"/api/providers/{provider_id}", json=request)
        assert updated.status_code == 200
        assert updated.json()["name"] == "Renamed"
        assert updated.json()["secrets"]["api_key"]["configured"] is True

        request.update({"enabled": False, "is_default": False})
        disabled = client.put(f"/api/providers/{provider_id}", json=request)
        assert disabled.json()["is_default"] is False
        disabled_capability = client.get("/api/capabilities").json()["items"][1]
        assert disabled_capability["default_provider_id"] is None
        assert disabled_capability["configured"] is False
        assert client.put(f"/api/providers/{provider_id}/default").status_code == 409
        assert client.delete(f"/api/providers/{provider_id}").json() == {"deleted": True}
        assert client.get(f"/api/providers/{provider_id}").status_code == 404


def test_provider_api_structured_validation_errors(tmp_path: Path) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    with TestClient(app) as client:
        response = client.post(
            "/api/providers",
            json={
                "capability": "llm",
                "adapter": "openai-speech",
                "name": "Bad",
                "base_url": "http://localhost/v1",
                "model": "model",
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"] == {
            "code": "incompatible_adapter",
            "message": "openai-speech does not support llm",
            "retryable": False,
        }


def test_cosyvoice_diagnostic_uses_framework_response_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))

    async def synthesize(*args: object, **kwargs: object) -> bytes:
        return bytes(320)

    monkeypatch.setattr(provider_api, "_cosyvoice_audio", synthesize)
    request = {
        "capability": "tts",
        "adapter": "cosyvoice2",
        "name": "Local CosyVoice2",
        "base_url": "http://127.0.0.1:50000",
        "model": "iic/CosyVoice2-0.5B",
        "settings": {"mode": "sft", "speaker_id": "中文女"},
        "secrets": {"api_key": "private-value"},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post("/api/tests/tts", json={"provider_id": provider_id, "text": "你好"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("audio/pcm")
        assert response.headers["x-evatar-audio-bytes"] == "320"
        assert response.content == bytes(320)
        assert "private-value" not in response.text


def test_funasr_provider_diagnostic_uses_websocket_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    observed: dict[str, object] = {}

    async def probe(provider: object, credentials: dict[str, str]) -> None:
        observed["provider"] = provider
        observed["credentials"] = credentials

    monkeypatch.setattr(provider_api, "_funasr_probe", probe)
    request = {
        "capability": "asr",
        "adapter": "funasr-streaming",
        "name": "Local FunASR",
        "base_url": "http://127.0.0.1:10095",
        "model": "paraformer-zh",
        "settings": {
            "websocket_url": "ws://127.0.0.1:10095",
            "mode": "2pass",
            "sample_rate": 16000,
        },
        "secrets": {"api_key": "private-value"},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post(f"/api/providers/{provider_id}/test")

    assert response.status_code == 200
    assert response.json()["output"] == {
        "protocol": "funasr-websocket",
        "mode": "2pass",
    }
    assert observed["credentials"] == {"api_key": "private-value"}
    assert "private-value" not in response.text


def test_funasr_audio_test_uses_uploaded_wav_over_websocket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    observed: dict[str, object] = {}

    async def transcribe(provider: object, credentials: dict[str, str], pcm: bytes) -> str:
        observed.update(provider=provider, credentials=credentials, pcm=pcm)
        return "你好 Evatar"

    monkeypatch.setattr(provider_api, "_funasr_transcribe", transcribe)
    request = {
        "capability": "asr",
        "adapter": "funasr-streaming",
        "name": "Local FunASR",
        "base_url": "http://127.0.0.1:10095",
        "model": "paraformer-zh",
        "settings": {
            "websocket_url": "ws://127.0.0.1:10095",
            "mode": "2pass",
            "sample_rate": 16000,
        },
        "secrets": {"api_key": "private-value"},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post(
            f"/api/tests/asr?provider_id={provider_id}",
            files={"audio": ("voice.wav", provider_api._silent_wav(), "audio/wav")},
        )

    assert response.status_code == 200
    assert response.json()["transcript"] == "你好 Evatar"
    assert response.json()["timing"]["total_ms"] >= 0
    assert observed["credentials"] == {"api_key": "private-value"}
    assert observed["pcm"] == bytes(3200)
    assert "private-value" not in response.text


def test_funasr_wav_conversion_downmixes_and_resamples() -> None:
    wav = io.BytesIO()
    with wave.open(wav, "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(struct.pack("<" + "h" * 1600, *([1000, -1000] * 800)))

    pcm = provider_api._funasr_pcm_from_upload(wav.getvalue(), sample_rate=16000)
    samples = array("h")
    samples.frombytes(pcm)

    assert len(pcm) == 3200
    assert max(abs(sample) for sample in samples) <= 1


def test_funasr_wav_conversion_accepts_float32() -> None:
    samples = struct.pack("<" + "f" * 8, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, -2.0, float("nan"))
    fmt = struct.pack("<HHIIHH", 3, 1, 16000, 64000, 4, 32)
    wav = (
        b"RIFF"
        + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(samples))
        + b"WAVEfmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"data"
        + struct.pack("<I", len(samples))
        + samples
    )

    pcm = provider_api._funasr_pcm_from_upload(wav, sample_rate=16000)
    converted = array("h")
    converted.frombytes(pcm)

    assert converted.tolist() == [-32768, -16384, 0, 16384, 32767, 32767, -32768, 0]


@pytest.mark.asyncio
async def test_funasr_probe_uses_official_websocket_exchange() -> None:
    class FakeWebSocket:
        def __init__(self, responses: list[str]) -> None:
            self.responses = responses
            self.sent: list[object] = []

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def send(self, value: object) -> None:
            self.sent.append(value)

        async def recv(self) -> str:
            return self.responses.pop(0)

    websocket = FakeWebSocket(
        [json.dumps({"mode": "2pass-offline", "is_final": True, "text": "你好"})]
    )
    connection: dict[str, object] = {}

    def connect(url: str, **kwargs: object) -> FakeWebSocket:
        connection.update({"url": url, **kwargs})
        return websocket

    provider = SimpleNamespace(
        settings={
            "websocket_url": "ws://127.0.0.1:10095",
            "mode": "2pass",
            "sample_rate": 16000,
            "chunk_size": "5,10,5",
            "language": "zh",
        }
    )
    transcript = await provider_api._funasr_transcribe(
        provider, {"api_key": "secret"}, bytes(3200), connect=connect
    )

    start = json.loads(str(websocket.sent[0]))
    assert start["mode"] == "2pass"
    assert start["audio_fs"] == 16000
    assert start["language"] == "zh"
    assert websocket.sent[1] == bytes(3200)
    assert json.loads(str(websocket.sent[2])) == {"is_speaking": False, "is_end": True}
    assert connection["subprotocols"] == ["binary"]
    assert connection["additional_headers"] == {"Authorization": "Bearer secret"}
    assert transcript == "你好"

    malformed = FakeWebSocket(["not-json"])
    with pytest.raises(ProviderRequestError) as caught:
        await provider_api._funasr_transcribe(
            provider, {}, bytes(3200), connect=lambda *args, **kwargs: malformed
        )
    assert caught.value.error.code == "malformed_response"
