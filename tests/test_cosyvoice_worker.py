from collections.abc import Iterator

import numpy as np
from fastapi.testclient import TestClient

from evatar_framework.workers.cosyvoice import create_app


class _FakeSpeechEngine:
    sample_rate = 24000
    voice_id = "fixed"

    def synthesize(self, text: str, speed: float) -> Iterator[bytes]:
        assert text == "你好"
        assert speed == 1.0
        yield np.array([0, 100, -100], dtype="<i2").tobytes()


def test_cosyvoice_endpoint_streams_fixed_voice_pcm() -> None:
    with TestClient(create_app(_FakeSpeechEngine())) as client:
        health = client.get("/health").json()
        assert health == {"status": "ready", "voice": "fixed", "sample_rate": 24000}
        response = client.post("/v1/audio/speech", json={
            "model": "cosyvoice2-fixed",
            "input": "你好",
            "voice": "fixed",
            "response_format": "pcm",
        })
        assert response.status_code == 200
        assert response.content == np.array([0, 100, -100], dtype="<i2").tobytes()
        assert response.headers["x-audio-sample-rate"] == "24000"


def test_cosyvoice_endpoint_rejects_runtime_voice_selection() -> None:
    with TestClient(create_app(_FakeSpeechEngine())) as client:
        response = client.post("/v1/audio/speech", json={
            "model": "cosyvoice2-fixed",
            "input": "你好",
            "voice": "other",
        })
        assert response.status_code == 400
