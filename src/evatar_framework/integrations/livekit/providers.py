from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

from ...providers.contracts import Capability, ProviderContractError
from ...providers.service import ProviderService


@dataclass(frozen=True)
class LiveKitProviders:
    stt: Any
    llm: Any
    tts: Any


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


def resolve_livekit_providers(service: ProviderService) -> LiveKitProviders:
    openai = preload_livekit_plugins()
    asr, asr_secrets = service.resolve_default(Capability.ASR)
    llm, llm_secrets = service.resolve_default(Capability.LLM)
    tts, tts_secrets = service.resolve_default(Capability.TTS)
    if asr.adapter_id not in {"remote-streaming-asr", "sherpa-onnx-streaming"}:
        raise ProviderContractError(
            "incompatible_realtime_asr",
            "the default ASR provider does not support realtime streaming",
        )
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
    if asr.adapter_id == "remote-streaming-asr":
        websocket_url = asr.settings.get("websocket_url")
        if not isinstance(websocket_url, str):
            raise ProviderContractError("invalid_settings", "ASR WebSocket URL is missing")
        from .remote_stt import RemoteStreamingSTT

        stt_adapter: Any = RemoteStreamingSTT(
            websocket_url=websocket_url,
            model=asr.model,
            sample_rate=int(asr.settings.get("sample_rate", 16000)),
            api_key=asr_secrets.get("api_key"),
        )
    else:
        SherpaOnnxSTT = _external_plugin_type("SherpaOnnxSTT")
        stt_adapter = SherpaOnnxSTT(
            tokens_path=str(asr.settings.get("tokens_path", "")),
            encoder_path=str(asr.settings.get("encoder_path", "")),
            decoder_path=str(asr.settings.get("decoder_path", "")),
            joiner_path=str(asr.settings.get("joiner_path", "")),
            model=asr.model,
            model_type=str(asr.settings.get("model_type", "zipformer")),
            sample_rate=int(asr.settings.get("sample_rate", 16000)),
            feature_dim=int(asr.settings.get("feature_dim", 80)),
            num_threads=int(asr.settings.get("num_threads", 2)),
            decoding_method=str(asr.settings.get("decoding_method", "greedy_search")),
            max_active_paths=int(asr.settings.get("max_active_paths", 4)),
            endpoint_silence=float(asr.settings.get("endpoint_silence", 0.8)),
            min_rms=float(asr.settings.get("min_rms", 0.01)),
            min_speech_duration=float(asr.settings.get("min_speech_duration", 0.1)),
            pre_roll_duration=float(asr.settings.get("pre_roll_duration", 0.2)),
            language=str(asr.settings.get("language", "")),
        )
    if tts.adapter_id == "openai-speech":
        tts_adapter: Any = openai.TTS(
            model=tts.model,
            voice=str(tts.settings.get("voice", "alloy")),
            base_url=tts.base_url,
            api_key=tts_secrets.get("api_key", "local"),
            response_format=str(tts.settings.get("response_format", "pcm")),
        )
    elif tts.adapter_id == "piper":
        PiperTTS = _external_plugin_type("PiperTTS")
        speaker_id = tts.settings.get("speaker_id")
        tts_adapter = PiperTTS(
            model_path=str(tts.settings.get("model_path", "")),
            config_path=str(tts.settings["config_path"]) if tts.settings.get("config_path") else None,
            model=tts.model,
            speed=float(tts.settings.get("speed", 1.0)),
            volume=float(tts.settings.get("volume", 1.0)),
            noise_scale=float(tts.settings.get("noise_scale", 0.667)),
            noise_w=float(tts.settings.get("noise_w", 0.8)),
            speaker_id=int(str(speaker_id)) if speaker_id not in {None, ""} else None,
            max_audio_bytes=int(tts.settings.get("max_audio_bytes", 20971520)),
        )
    elif tts.adapter_id == "sherpa-melo-tts":
        SherpaMeloTTS = _external_plugin_type("SherpaMeloTTS")
        tts_adapter = SherpaMeloTTS(
            model_path=str(tts.settings.get("model_path", "")),
            lexicon_path=str(tts.settings.get("lexicon_path", "")),
            tokens_path=str(tts.settings.get("tokens_path", "")),
            date_fst=str(tts.settings.get("date_fst", "")),
            number_fst=str(tts.settings.get("number_fst", "")),
            phone_fst=str(tts.settings.get("phone_fst", "")),
            model=tts.model,
            num_threads=int(tts.settings.get("num_threads", 2)),
            sid=int(tts.settings.get("sid", 0)),
            speed=float(tts.settings.get("speed", 1.0)),
            noise_scale=float(tts.settings.get("noise_scale", 0.667)),
            noise_scale_w=float(tts.settings.get("noise_scale_w", 0.8)),
            max_chunk_chars=int(tts.settings.get("max_chunk_chars", 32)),
            max_audio_bytes=int(tts.settings.get("max_audio_bytes", 20971520)),
        )
    else:
        raise ProviderContractError("incompatible_adapter", "unsupported realtime TTS adapter")
    return LiveKitProviders(
        stt=stt_adapter,
        llm=openai.LLM(**llm_kwargs),
        tts=tts_adapter,
    )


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
