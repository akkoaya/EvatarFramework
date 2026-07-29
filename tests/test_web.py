from pathlib import Path

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("livekit.api")
from fastapi.testclient import TestClient

from evatar_framework.core.config import Settings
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
        token = client.post("/api/token", json={"identity": "browser-test", "wake_mode": "continuous"})
        assert token.status_code == 200
        assert token.json()["room"] == settings.livekit_room
        assert token.json()["session_event_topic"] == "consumer.session.events"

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
