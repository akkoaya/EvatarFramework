from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ...providers.contracts import Capability, ProviderContractError
from ...providers.service import ProviderService


@dataclass(frozen=True)
class LiveKitProviders:
    stt: Any
    llm: Any
    tts: Any


@dataclass(frozen=True, slots=True)
class LLMResolutionContext:
    session_id: str
    participant_identity: str
    participant_attributes: Mapping[str, str]


LLMAdapterFactory = Callable[[Any, dict[str, str], Any, LLMResolutionContext], Any]
_LLM_ADAPTER_FACTORIES: dict[str, LLMAdapterFactory] = {}


def register_livekit_llm_adapter(adapter_id: str, factory: LLMAdapterFactory) -> None:
    """Register a process-local LiveKit LLM factory owned by an application package."""
    if not adapter_id or adapter_id in _LLM_ADAPTER_FACTORIES:
        raise ProviderContractError("adapter_conflict", f"LLM adapter is already registered: {adapter_id}")
    _LLM_ADAPTER_FACTORIES[adapter_id] = factory


def preload_livekit_plugins() -> Any:
    """Register LiveKit plugins before jobs enter their worker thread."""
    try:
        return importlib.import_module("livekit.plugins.openai")
    except ImportError as exc:
        raise RuntimeError("livekit OpenAI plugin is required") from exc


def preload_external_plugins() -> None:
    """Load optional local adapters before the worker accepts any jobs.

    The sibling package is optional for deployments that use remote providers,
    so an absent top-level package is ignored.  Once the package is present,
    import failures are surfaced at worker startup instead of being deferred to
    a job thread where a plugin may miss its registration hook.
    """

    try:
        importlib.import_module("evatar_framework_plugins")
    except ModuleNotFoundError as exc:
        if exc.name == "evatar_framework_plugins":
            return
        raise ProviderContractError(
            "dependency_unavailable",
            "an external voice adapter dependency is unavailable; reinstall "
            "EvatarFramework-plugins",
        ) from exc
    except ImportError as exc:
        raise ProviderContractError(
            "dependency_unavailable",
            "external voice adapters could not be imported; reinstall EvatarFramework-plugins",
        ) from exc


def resolve_livekit_providers(
    service: ProviderService, *, llm_context: LLMResolutionContext | None = None
) -> LiveKitProviders:
    openai = preload_livekit_plugins()
    return LiveKitProviders(
        stt=resolve_livekit_stt(service, openai=openai),
        llm=resolve_livekit_llm(service, openai=openai, context=llm_context),
        tts=resolve_livekit_tts(service, openai=openai),
    )


def resolve_livekit_stt(
    service: ProviderService,
    *,
    openai: Any | None = None,
    settings_override: dict[str, Any] | None = None,
) -> Any:
    openai = openai or preload_livekit_plugins()
    asr, asr_secrets = service.resolve_default(Capability.ASR)
    asr_settings = {**asr.settings, **(settings_override or {})}
    if asr.adapter_id not in {"remote-streaming-asr", "sherpa-onnx-streaming"}:
        raise ProviderContractError(
            "incompatible_realtime_asr",
            "the default ASR provider does not support realtime streaming",
        )
    if asr.adapter_id == "remote-streaming-asr":
        websocket_url = asr_settings.get("websocket_url")
        if not isinstance(websocket_url, str):
            raise ProviderContractError("invalid_settings", "ASR WebSocket URL is missing")
        from .remote_stt import RemoteStreamingSTT

        return RemoteStreamingSTT(
            websocket_url=websocket_url,
            model=asr.model,
            sample_rate=int(asr_settings.get("sample_rate", 16000)),
            api_key=asr_secrets.get("api_key"),
        )
    SherpaOnnxSTT = _external_plugin_type("SherpaOnnxSTT")
    return SherpaOnnxSTT(
        tokens_path=str(asr_settings.get("tokens_path", "")),
        encoder_path=str(asr_settings.get("encoder_path", "")),
        decoder_path=str(asr_settings.get("decoder_path", "")),
        joiner_path=str(asr_settings.get("joiner_path", "")),
        model=asr.model,
        model_type=str(asr_settings.get("model_type", "zipformer")),
        sample_rate=int(asr_settings.get("sample_rate", 16000)),
        feature_dim=int(asr_settings.get("feature_dim", 80)),
        num_threads=int(asr_settings.get("num_threads", 2)),
        decoding_method=str(asr_settings.get("decoding_method", "greedy_search")),
        max_active_paths=int(asr_settings.get("max_active_paths", 4)),
        endpoint_silence=float(asr_settings.get("endpoint_silence", 0.8)),
        min_rms=float(asr_settings.get("min_rms", 0.01)),
        min_speech_duration=float(asr_settings.get("min_speech_duration", 0.1)),
        pre_roll_duration=float(asr_settings.get("pre_roll_duration", 0.2)),
        language=str(asr_settings.get("language", "")),
    )


def resolve_livekit_llm(
    service: ProviderService,
    *,
    openai: Any | None = None,
    context: LLMResolutionContext | None = None,
) -> Any:
    openai = openai or preload_livekit_plugins()
    llm, llm_secrets = service.resolve_default(Capability.LLM)
    factory = _LLM_ADAPTER_FACTORIES.get(llm.adapter_id)
    if factory is not None:
        if context is None:
            raise ProviderContractError(
                "resolution_context_required",
                f"{llm.adapter_id} requires a realtime session context",
            )
        return factory(llm, llm_secrets, openai, context)
    llm_kwargs: dict[str, Any] = {
        "model": llm.model,
        "base_url": llm.base_url,
        "api_key": llm_secrets.get("api_key", "local"),
        # AgentSession owns the single retry budget for all providers.
        "max_retries": 0,
    }
    reasoning = llm.settings.get("reasoning_effort")
    if reasoning:
        llm_kwargs["reasoning_effort"] = reasoning
    return openai.LLM(**llm_kwargs)


def resolve_livekit_tts(
    service: ProviderService,
    *,
    openai: Any | None = None,
    settings_override: dict[str, Any] | None = None,
) -> Any:
    openai = openai or preload_livekit_plugins()
    tts, tts_secrets = service.resolve_default(Capability.TTS)
    tts_settings = {**tts.settings, **(settings_override or {})}
    if tts.adapter_id == "openai-speech":
        return openai.TTS(
            model=tts.model,
            voice=str(tts_settings.get("voice", "alloy")),
            base_url=tts.base_url,
            api_key=tts_secrets.get("api_key", "local"),
            response_format=str(tts_settings.get("response_format", "pcm")),
        )
    if tts.adapter_id == "piper":
        PiperTTS = _external_plugin_type("PiperTTS")
        speaker_id = tts_settings.get("speaker_id")
        return PiperTTS(
            model_path=str(tts_settings.get("model_path", "")),
            config_path=str(tts_settings["config_path"]) if tts_settings.get("config_path") else None,
            model=tts.model,
            speed=float(tts_settings.get("speed", 1.0)),
            volume=float(tts_settings.get("volume", 1.0)),
            noise_scale=float(tts_settings.get("noise_scale", 0.667)),
            noise_w=float(tts_settings.get("noise_w", 0.8)),
            speaker_id=int(str(speaker_id)) if speaker_id not in {None, ""} else None,
            max_audio_bytes=int(tts_settings.get("max_audio_bytes", 20971520)),
        )
    if tts.adapter_id == "sherpa-melo-tts":
        SherpaMeloTTS = _external_plugin_type("SherpaMeloTTS")
        return SherpaMeloTTS(
            model_path=str(tts_settings.get("model_path", "")),
            lexicon_path=str(tts_settings.get("lexicon_path", "")),
            tokens_path=str(tts_settings.get("tokens_path", "")),
            date_fst=str(tts_settings.get("date_fst", "")),
            number_fst=str(tts_settings.get("number_fst", "")),
            phone_fst=str(tts_settings.get("phone_fst", "")),
            model=tts.model,
            num_threads=int(tts_settings.get("num_threads", 2)),
            sid=int(tts_settings.get("sid", 0)),
            speed=float(tts_settings.get("speed", 1.0)),
            noise_scale=float(tts_settings.get("noise_scale", 0.667)),
            noise_scale_w=float(tts_settings.get("noise_scale_w", 0.8)),
            max_chunk_chars=int(tts_settings.get("max_chunk_chars", 32)),
            max_audio_bytes=int(tts_settings.get("max_audio_bytes", 20971520)),
        )
    raise ProviderContractError("incompatible_adapter", "unsupported realtime TTS adapter")


def _external_plugin_type(name: str) -> Any:
    try:
        plugins = importlib.import_module("evatar_framework_plugins")
    except ModuleNotFoundError as exc:
        if exc.name != "evatar_framework_plugins":
            raise ProviderContractError(
                "dependency_unavailable",
                "an external voice adapter dependency is unavailable; reinstall "
                "EvatarFramework-plugins",
            ) from exc
        raise ProviderContractError(
            "dependency_unavailable",
            "external voice adapters require: pip install -e EvatarFramework-plugins",
        ) from exc
    except ImportError as exc:
        raise ProviderContractError(
            "dependency_unavailable",
            "external voice adapters could not be imported; reinstall EvatarFramework-plugins",
        ) from exc
    try:
        return getattr(plugins, name)
    except AttributeError as exc:
        raise ProviderContractError(
            "dependency_unavailable",
            f"external voice adapter {name} is missing; reinstall EvatarFramework-plugins",
        ) from exc
