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
