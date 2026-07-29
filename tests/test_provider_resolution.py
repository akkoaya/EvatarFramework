from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("livekit.agents")
from livekit.plugins import openai

from evatar_framework.integrations.livekit import remote_stt
from evatar_framework.integrations.livekit.providers import resolve_livekit_providers
from evatar_framework.providers.contracts import Capability, ProviderContractError, ProviderWrite
from evatar_framework.providers.secrets import AESGCMSecretStore
from evatar_framework.providers.service import ProviderService
from evatar_framework.providers.store import ProviderStore


def _service(tmp_path: Path) -> ProviderService:
    return ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"), AESGCMSecretStore(bytes(32))
    )


def _write(capability: Capability, adapter: str, settings: dict[str, Any]) -> ProviderWrite:
    return ProviderWrite(
        capability,
        adapter,
        capability.value.upper(),
        "http://provider/v1",
        "model",
        settings,
        {"api_key": f"{capability.value}-secret"},
        True,
        True,
    )


def test_resolution_requires_all_enabled_defaults(tmp_path: Path) -> None:
    with pytest.raises(ProviderContractError) as caught:
        resolve_livekit_providers(_service(tmp_path))
    assert caught.value.code == "default_not_configured"


def test_resolution_rejects_batch_asr_for_realtime_session(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.create(_write(Capability.ASR, "openai-transcription", {}))
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(_write(Capability.TTS, "openai-speech", {"voice": "alloy"}))
    with pytest.raises(ProviderContractError) as caught:
        resolve_livekit_providers(service)
    assert caught.value.code == "incompatible_realtime_asr"


def test_resolution_constructs_protocol_adapters_with_decrypted_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.create(
        _write(
            Capability.ASR,
            "remote-streaming-asr",
            {"websocket_url": "ws://provider/stream", "sample_rate": 16000},
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {"reasoning_effort": "low"}))
    service.create(
        _write(Capability.TTS, "openai-speech", {"voice": "voice", "response_format": "pcm"})
    )
    monkeypatch.setattr(
        remote_stt, "RemoteStreamingSTT", lambda **kwargs: SimpleNamespace(**kwargs)
    )
    monkeypatch.setattr(openai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))
    monkeypatch.setattr(openai, "TTS", lambda **kwargs: SimpleNamespace(**kwargs))
    selected = resolve_livekit_providers(service)
    assert selected.stt.api_key == "asr-secret"
    assert selected.stt.websocket_url == "ws://provider/stream"
    assert selected.llm.api_key == "llm-secret"
    assert selected.llm.reasoning_effort == "low"
    assert selected.tts.api_key == "tts-secret"
    assert selected.tts.voice == "voice"
