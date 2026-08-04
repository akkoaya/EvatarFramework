import io
import struct
import wave
from array import array
from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("multipart")
from fastapi import FastAPI
from fastapi.testclient import TestClient

from evatar_framework.core.config import Settings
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
            "piper",
            "sherpa-melo-tts",
            "sherpa-onnx-streaming",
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


def test_piper_diagnostic_uses_framework_response_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))

    async def synthesize(*args: object, **kwargs: object) -> bytes:
        return bytes(320)

    monkeypatch.setattr(provider_api, "_piper_audio", synthesize)
    request = {
        "capability": "tts",
        "adapter": "piper",
        "name": "Local Piper",
        "base_url": "local://piper",
        "model": "zh_CN-huayan-medium",
        "settings": {
            "model_path": "models/zh_CN-huayan-medium.onnx",
            "config_path": str(tmp_path / "voice.onnx.json"),
        },
        "secrets": {},
        "enabled": True,
        "is_default": True,
    }
    (tmp_path / "voice.onnx.json").write_text(
        '{"audio": {"sample_rate": 22050}}', encoding="utf-8"
    )
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post("/api/tests/tts", json={"provider_id": provider_id, "text": "你好"})
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("audio/wav")
        assert response.headers["x-audio-sample-rate"] == "22050"
        assert response.headers["x-evatar-audio-bytes"] == str(len(response.content))
        with wave.open(io.BytesIO(response.content), "rb") as wav:
            assert wav.getframerate() == 22050
            assert wav.getnchannels() == 1
            assert wav.getsampwidth() == 2
            assert wav.readframes(wav.getnframes()) == bytes(320)


def test_melo_diagnostic_uses_model_sample_rate_and_wav_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))

    async def synthesize(*args: object, **kwargs: object) -> tuple[bytes, int]:
        return bytes(882), 44100

    monkeypatch.setattr(provider_api, "_sherpa_melo_audio", synthesize)
    request = {
        "capability": "tts",
        "adapter": "sherpa-melo-tts",
        "name": "Local MeloTTS",
        "base_url": "local://sherpa-melo-tts",
        "model": "vits-melo-tts-zh_en",
        "settings": {
            "model_path": "models/melo/model.onnx",
            "lexicon_path": "models/melo/lexicon.txt",
            "tokens_path": "models/melo/tokens.txt",
            "date_fst": "models/melo/date.fst",
            "number_fst": "models/melo/number.fst",
            "phone_fst": "models/melo/phone.fst",
        },
        "secrets": {},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post("/api/tests/tts", json={"provider_id": provider_id, "text": "你好"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/wav")
    assert response.headers["x-audio-sample-rate"] == "44100"
    with wave.open(io.BytesIO(response.content), "rb") as wav:
        assert wav.getframerate() == 44100
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.readframes(wav.getnframes()) == bytes(882)


def test_sherpa_provider_diagnostic_loads_local_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    observed: dict[str, object] = {}

    async def transcribe(provider: object, pcm: bytes) -> str:
        observed.update(provider=provider, pcm=pcm)
        return ""

    monkeypatch.setattr(provider_api, "_sherpa_transcribe", transcribe)
    request = {
        "capability": "asr",
        "adapter": "sherpa-onnx-streaming",
        "name": "Local Sherpa",
        "base_url": "local://sherpa-onnx",
        "model": "streaming-zipformer-zh-14M-int8",
        "settings": {
            "tokens_path": "models/tokens.txt",
            "encoder_path": "models/encoder.onnx",
            "decoder_path": "models/decoder.onnx",
            "joiner_path": "models/joiner.onnx",
            "sample_rate": 16000,
        },
        "secrets": {},
        "enabled": True,
        "is_default": True,
    }
    with TestClient(app) as client:
        provider_id = client.post("/api/providers", json=request).json()["id"]
        response = client.post(f"/api/providers/{provider_id}/test")

    assert response.status_code == 200
    assert response.json()["output"] == {
        "runtime": "sherpa-onnx",
        "provider": "cpu",
    }
    assert observed["pcm"] == bytes(3200)


def test_sherpa_audio_test_uses_uploaded_wav(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()
    app.include_router(create_provider_router(Settings(data_dir=tmp_path)))
    observed: dict[str, object] = {}

    async def transcribe(provider: object, pcm: bytes) -> str:
        observed.update(provider=provider, pcm=pcm)
        return "你好 Evatar"

    monkeypatch.setattr(provider_api, "_sherpa_transcribe", transcribe)
    request = {
        "capability": "asr",
        "adapter": "sherpa-onnx-streaming",
        "name": "Local Sherpa",
        "base_url": "local://sherpa-onnx",
        "model": "streaming-zipformer-zh-14M-int8",
        "settings": {
            "tokens_path": "models/tokens.txt",
            "encoder_path": "models/encoder.onnx",
            "decoder_path": "models/decoder.onnx",
            "joiner_path": "models/joiner.onnx",
            "sample_rate": 16000,
        },
        "secrets": {},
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
    assert observed["pcm"] == bytes(3200)


def test_asr_wav_conversion_downmixes_and_resamples() -> None:
    wav = io.BytesIO()
    with wave.open(wav, "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(8000)
        output.writeframes(struct.pack("<" + "h" * 1600, *([1000, -1000] * 800)))

    pcm = provider_api._pcm_from_upload(wav.getvalue(), sample_rate=16000)
    samples = array("h")
    samples.frombytes(pcm)

    assert len(pcm) == 3200
    assert max(abs(sample) for sample in samples) <= 1


def test_asr_wav_conversion_accepts_float32() -> None:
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

    pcm = provider_api._pcm_from_upload(wav, sample_rate=16000)
    converted = array("h")
    converted.frombytes(pcm)

    assert converted.tolist() == [-32768, -16384, 0, 16384, 32767, 32767, -32768, 0]
