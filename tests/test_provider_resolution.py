from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("livekit.agents")
from livekit.plugins import openai

from evatar_framework.integrations.livekit import providers as livekit_providers
from evatar_framework.integrations.livekit import remote_stt
from evatar_framework.integrations.livekit.providers import (
    LLMResolutionContext,
    preload_external_plugins,
    preload_livekit_plugins,
    register_livekit_llm_adapter,
    resolve_livekit_providers,
)
from evatar_framework.providers.contracts import (
    AdapterDefinition,
    Capability,
    FieldKind,
    FieldSchema,
    ProviderContractError,
    ProviderWrite,
)
from evatar_framework.providers.registry import register_adapter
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


def test_preload_external_plugins_distinguishes_absent_package_from_broken_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def absent(name: str) -> object:
        raise ModuleNotFoundError(name="evatar_framework_plugins")

    monkeypatch.setattr(livekit_providers.importlib, "import_module", absent)
    preload_external_plugins()

    def broken(name: str) -> object:
        raise ModuleNotFoundError(name="sherpa_onnx")

    monkeypatch.setattr(livekit_providers.importlib, "import_module", broken)
    with pytest.raises(ProviderContractError, match="reinstall"):
        preload_external_plugins()


def _write(capability: Capability, adapter: str, settings: dict[str, Any]) -> ProviderWrite:
    return ProviderWrite(
        capability,
        adapter,
        capability.value.upper(),
        (
            "local://piper"
            if adapter == "piper"
            else "local://sherpa-melo-tts"
            if adapter == "sherpa-melo-tts"
            else "local://sherpa-onnx"
            if adapter == "sherpa-onnx-streaming"
            else "http://provider/v1"
        ),
        "model",
        settings,
        (
            {}
            if adapter in {"piper", "sherpa-melo-tts", "sherpa-onnx-streaming"}
            else {"api_key": f"{capability.value}-secret"}
        ),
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
    model = tmp_path / "zh_CN-huayan-medium.onnx"
    config = tmp_path / "zh_CN-huayan-medium.onnx.json"
    model.write_bytes(b"onnx")
    config.write_text("{}", encoding="utf-8")
    sherpa_paths = {
        name: str(tmp_path / filename)
        for name, filename in {
            "tokens_path": "tokens.txt",
            "encoder_path": "encoder.onnx",
            "decoder_path": "decoder.onnx",
            "joiner_path": "joiner.onnx",
        }.items()
    }
    for path in sherpa_paths.values():
        Path(path).write_bytes(b"model")
    service = _service(tmp_path)
    service.create(
        _write(
            Capability.ASR,
            "sherpa-onnx-streaming",
            {**sherpa_paths, "model_type": "zipformer2"},
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(
        _write(
            Capability.TTS,
            "piper",
            {"model_path": str(model), "config_path": str(config), "speaker_id": "2"},
        )
    )
    monkeypatch.setattr(
        livekit_providers,
        "_external_plugin_type",
        lambda name: lambda **kwargs: SimpleNamespace(**kwargs),
    )
    monkeypatch.setattr(openai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))
    selected = resolve_livekit_providers(service)
    assert selected.stt.encoder_path == sherpa_paths["encoder_path"]
    assert selected.stt.model_type == "zipformer2"
    assert selected.stt.num_threads == 2
    assert selected.stt.min_rms == pytest.approx(0.01)
    assert selected.stt.min_speech_duration == pytest.approx(0.1)
    assert selected.stt.pre_roll_duration == pytest.approx(0.2)
    assert selected.tts.model_path == str(model)
    assert selected.tts.speaker_id == 2
    assert not hasattr(selected.tts, "api_key")


def test_resolution_constructs_sherpa_melo_tts_plugin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sherpa_paths = {
        name: str(tmp_path / filename)
        for name, filename in {
            "tokens_path": "tokens.txt",
            "encoder_path": "encoder.onnx",
            "decoder_path": "decoder.onnx",
            "joiner_path": "joiner.onnx",
        }.items()
    }
    melo_paths = {
        name: str(tmp_path / filename)
        for name, filename in {
            "model_path": "model.onnx",
            "lexicon_path": "lexicon.txt",
            "tokens_path": "tts-tokens.txt",
            "date_fst": "date.fst",
            "number_fst": "number.fst",
            "phone_fst": "phone.fst",
        }.items()
    }
    for path in (*sherpa_paths.values(), *melo_paths.values()):
        Path(path).write_bytes(b"model")
    service = _service(tmp_path)
    service.create(_write(Capability.ASR, "sherpa-onnx-streaming", sherpa_paths))
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(
        _write(Capability.TTS, "sherpa-melo-tts", {**melo_paths, "sid": 0, "num_threads": 2})
    )
    monkeypatch.setattr(
        livekit_providers,
        "_external_plugin_type",
        lambda name: lambda **kwargs: SimpleNamespace(**kwargs),
    )
    monkeypatch.setattr(openai, "LLM", lambda **kwargs: SimpleNamespace(**kwargs))

    selected = resolve_livekit_providers(service)

    assert selected.tts.model_path == melo_paths["model_path"]
    assert selected.tts.lexicon_path == melo_paths["lexicon_path"]
    assert selected.tts.date_fst == melo_paths["date_fst"]
    assert selected.tts.sid == 0
    assert selected.tts.num_threads == 2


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
            "sherpa-onnx-streaming",
            {
                "tokens_path": "tokens.txt",
                "encoder_path": "encoder.onnx",
                "decoder_path": "decoder.onnx",
                "joiner_path": "joiner.onnx",
            },
        )
    )
    service.create(_write(Capability.LLM, "openai-chat", {}))
    service.create(_write(Capability.TTS, "openai-speech", {"voice": "alloy"}))

    def missing(name: str) -> Any:
        raise ProviderContractError("dependency_unavailable", "install plugins")

    monkeypatch.setattr(livekit_providers, "_external_plugin_type", missing)
    with pytest.raises(ProviderContractError) as caught:
        resolve_livekit_providers(service)
    assert caught.value.code == "dependency_unavailable"


def test_application_llm_adapter_receives_session_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter_id = f"test-harness-{tmp_path.name}"
    register_adapter(
        AdapterDefinition(
            adapter_id,
            Capability.LLM,
            "Test harness",
            (FieldSchema("api_key", FieldKind.SECRET, "API key"),),
        )
    )
    captured: dict[str, object] = {}

    def factory(provider: object, secrets: dict[str, str], module: object, context: object) -> object:
        captured.update(provider=provider, secrets=secrets, module=module, context=context)
        return SimpleNamespace(adapter=adapter_id)

    register_livekit_llm_adapter(adapter_id, factory)
    service = _service(tmp_path)
    service.create(_write(Capability.LLM, adapter_id, {}))
    context = LLMResolutionContext("room-1", "desktop-1", {"conversation_id": "chat-1"})
    selected = livekit_providers.resolve_livekit_llm(service, openai=openai, context=context)
    assert selected.adapter == adapter_id
    assert captured["context"] == context


def test_application_llm_adapter_requires_context(tmp_path: Path) -> None:
    adapter_id = f"test-context-{tmp_path.name}"
    register_adapter(
        AdapterDefinition(
            adapter_id,
            Capability.LLM,
            "Test context",
            (FieldSchema("api_key", FieldKind.SECRET, "API key"),),
        )
    )
    register_livekit_llm_adapter(adapter_id, lambda *_: object())
    service = _service(tmp_path)
    service.create(_write(Capability.LLM, adapter_id, {}))
    with pytest.raises(ProviderContractError) as caught:
        livekit_providers.resolve_livekit_llm(service, openai=openai)
    assert caught.value.code == "resolution_context_required"
