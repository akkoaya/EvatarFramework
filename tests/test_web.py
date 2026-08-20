import base64
import json
from pathlib import Path
from typing import Any

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("livekit.api")
from fastapi.testclient import TestClient

from evatar_framework.core.config import Settings
from evatar_framework.providers.speaker.store import EcapaTDNNProvider
from evatar_framework.runtime import provider_api
from evatar_framework.runtime.web import create_app


def test_web_health_token_and_registration(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        speaker_embedding_dim=3,
        registration_utterances=2,
        session_event_topic="consumer.session.events",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json()["status"] == "ok"
        voice_health = client.get("/api/voice/health")
        assert voice_health.status_code == 200
        health_body = voice_health.json()
        assert set(health_body["components"]) == {
            "livekit",
            "agent_worker",
            "asr",
            "llm",
            "tts",
        }
        assert health_body["status"] in {"ready", "degraded", "unavailable"}
        assert all("latency_ms" in item for item in health_body["components"].values())
        token = client.post(
            "/api/token",
            json={
                "identity": "browser-test",
                "wake_mode": "continuous",
                "wake_word": "hey_evatar",
            },
        )
        assert token.status_code == 200
        first_room = token.json()["room"]
        assert first_room.startswith(f"{settings.livekit_room}-")
        assert token.json()["session_event_topic"] == "consumer.session.events"
        assert token.json()["session_control_topic"] == settings.session_control_topic
        encoded_payload = token.json()["token"].split(".")[1]
        encoded_payload += "=" * (-len(encoded_payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(encoded_payload))
        assert claims["video"]["room"] == first_room
        assert claims["attributes"] == {
            "wake_mode": "continuous",
            "client": "browser",
            "wake_word": "hey_evatar",
        }
        hands_free = client.post(
            "/api/token", json={"identity": "hands-free", "wake_mode": "disabled"}
        )
        assert hands_free.status_code == 200
        assert hands_free.json()["room"].startswith(f"{settings.livekit_room}-")
        assert hands_free.json()["room"] != first_room
        hands_free_payload = hands_free.json()["token"].split(".")[1]
        hands_free_payload += "=" * (-len(hands_free_payload) % 4)
        hands_free_claims = json.loads(base64.urlsafe_b64decode(hands_free_payload))
        assert hands_free_claims["video"]["room"] == hands_free.json()["room"]
        assert hands_free_claims["attributes"] == {
            "wake_mode": "disabled",
            "client": "browser",
        }
        voiceprint = client.post(
            "/api/token",
            json={"identity": "voiceprint-test", "wake_mode": "disabled", "voiceprint": True},
        )
        assert voiceprint.status_code == 200
        voiceprint_payload = voiceprint.json()["token"].split(".")[1]
        voiceprint_payload += "=" * (-len(voiceprint_payload) % 4)
        voiceprint_claims = json.loads(base64.urlsafe_b64decode(voiceprint_payload))
        assert voiceprint_claims["attributes"] == {
            "wake_mode": "disabled",
            "client": "browser",
            "voiceprint": "1",
        }
        assert client.post(
            "/api/token", json={"identity": "bad", "wake_mode": "unknown"}
        ).status_code == 422

        assert client.put("/api/users", json={"user_id": "u1", "display_name": "Alice"}).status_code == 200
        assert client.post("/api/registrations", json={"user_id": "u1"}).status_code == 200
        assert client.post("/api/registrations/u1/embeddings", json={"embedding": [1, 0, 0]}).json()["complete"] is False
        assert client.post("/api/registrations/u1/embeddings", json={"embedding": [1, 0.1, 0]}).json()["complete"] is True
        assert client.post("/api/registrations/u1/complete").status_code == 200
        assert client.delete("/api/users/u1").json()["deleted"] is True


def test_console_client_route_serves_react_entry(tmp_path: Path) -> None:
    with TestClient(create_app(Settings(data_dir=tmp_path))) as client:
        response = client.get("/providers")
        assert response.status_code == 200
        assert '<div id="root"></div>' in response.text


def test_registration_utterance_upload_registers_speaker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    def fake_embed(self: object, pcm16: bytes, sample_rate: int) -> np.ndarray[Any, Any]:
        return np.ones(3, dtype=np.float32)

    monkeypatch.setattr(EcapaTDNNProvider, "embed", fake_embed)
    settings = Settings(data_dir=tmp_path, speaker_embedding_dim=3, registration_utterances=2)
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/registrations", json={"user_id": "u2"}).status_code == 200
        wav = provider_api._silent_wav()
        first = client.post(
            "/api/registrations/u2/utterances",
            files={"audio": ("utterance.wav", wav, "audio/wav")},
        )
        assert first.status_code == 200
        assert first.json() == {"user_id": "u2", "collected": 1, "complete": False}
        second = client.post(
            "/api/registrations/u2/utterances",
            files={"audio": ("utterance.wav", wav, "audio/wav")},
        )
        assert second.json()["complete"] is True
        assert client.post("/api/registrations/u2/complete").json()["registered"] is True
