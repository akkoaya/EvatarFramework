from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("livekit.agents")
from livekit.plugins import openai

from evatar_framework.integrations.livekit import providers as livekit_providers
from evatar_framework.integrations.livekit import remote_stt
from evatar_framework.integrations.livekit.providers import (
    preload_livekit_plugins,
    resolve_livekit_providers,
)
from evatar_framework.providers.contracts import Capability, ProviderContractError, ProviderWrite
from evatar_framework.providers.secrets import AESGCMSecretStore
from evatar_framework.providers.service import ProviderService
from evatar_framework.providers.store import ProviderStore


def _service(tmp_path: Path) -> ProviderService:
    return ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"), AESGCMSecretStore(bytes(32))
    )


def test_preload_livekit_plugins_uses_the_explicit_openai_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imported: list[str] = []

    def load(name: str) -> object:
        imported.append(name)
        return openai

    monkeypatch.setattr(livekit_providers.importlib, "import_module", load)
    assert preload_livekit_plugins() is openai
    assert imported == ["livekit.plugins.openai"]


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


def test_resolution_constructs_vendor_plugins_without_exposing_livekit_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.create(
        _write(
            Capability.ASR,
            "funasr-streaming",
            {"websocket_url": "ws://provider/stream", "mode": "2pass"},
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(_write(Capability.TTS, "cosyvoice2", {"mode": "sft", "speaker_id": "中文女"}))
    monkeypatch.setattr(
        livekit_providers,
        "_external_plugin_types",
        lambda: (
            lambda **kwargs: SimpleNamespace(**kwargs),
            lambda **kwargs: SimpleNamespace(**kwargs),
        ),
    )
    monkeypatch.setattr(openai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))
    selected = resolve_livekit_providers(service)
    assert selected.stt.websocket_url == "ws://provider/stream"
    assert selected.stt.api_key == "asr-secret"
    assert selected.tts.base_url == "http://provider/v1"
    assert selected.tts.speaker_id == "中文女"
    assert selected.tts.api_key == "tts-secret"


def test_resolution_disables_provider_reasoning_when_configured_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.create(
        _write(
            Capability.ASR,
            "remote-streaming-asr",
            {"websocket_url": "ws://provider/stream"},
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {"reasoning_effort": "none"}))
    service.create(_write(Capability.TTS, "openai-speech", {"voice": "voice"}))
    monkeypatch.setattr(
        remote_stt, "RemoteStreamingSTT", lambda **kwargs: SimpleNamespace(**kwargs)
    )
    monkeypatch.setattr(openai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))
    monkeypatch.setattr(openai, "TTS", lambda **kwargs: SimpleNamespace(**kwargs))

    selected = resolve_livekit_providers(service)

    assert selected.llm.reasoning_effort == "none"


def test_vendor_resolution_reports_missing_plugin_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.create(
        _write(
            Capability.ASR,
            "funasr-streaming",
            {"websocket_url": "ws://provider/stream", "mode": "online"},
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(_write(Capability.TTS, "openai-speech", {"voice": "alloy"}))

    def missing() -> tuple[Any, Any]:
        raise ProviderContractError("dependency_unavailable", "install plugins")

    monkeypatch.setattr(livekit_providers, "_external_plugin_types", missing)
    with pytest.raises(ProviderContractError) as caught:
        resolve_livekit_providers(service)
    assert caught.value.code == "dependency_unavailable"
