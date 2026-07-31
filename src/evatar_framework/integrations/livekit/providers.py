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


def resolve_livekit_providers(service: ProviderService) -> LiveKitProviders:
    openai = preload_livekit_plugins()
    asr, asr_secrets = service.resolve_default(Capability.ASR)
    llm, llm_secrets = service.resolve_default(Capability.LLM)
    tts, tts_secrets = service.resolve_default(Capability.TTS)
    if asr.adapter_id not in {"remote-streaming-asr", "funasr-streaming"}:
        raise ProviderContractError(
            "incompatible_realtime_asr",
            "the default ASR provider does not support realtime streaming",
        )
    websocket_url = asr.settings.get("websocket_url")
    if not isinstance(websocket_url, str):
        raise ProviderContractError("invalid_settings", "ASR WebSocket URL is missing")
    llm_kwargs: dict[str, Any] = {
        "model": llm.model,
        "base_url": llm.base_url,
        "api_key": llm_secrets.get("api_key", "local"),
    }
    reasoning = llm.settings.get("reasoning_effort")
    if reasoning:
        llm_kwargs["reasoning_effort"] = reasoning
    if asr.adapter_id == "remote-streaming-asr":
        from .remote_stt import RemoteStreamingSTT

        stt_adapter: Any = RemoteStreamingSTT(
            websocket_url=websocket_url,
            model=asr.model,
            sample_rate=int(asr.settings.get("sample_rate", 16000)),
            api_key=asr_secrets.get("api_key"),
        )
    else:
        FunASRSTT, _ = _external_plugin_types()
        stt_adapter = FunASRSTT(
            websocket_url=websocket_url,
            model=asr.model,
            mode=str(asr.settings.get("mode", "2pass")),
            sample_rate=int(asr.settings.get("sample_rate", 16000)),
            chunk_size=_chunk_size(asr.settings.get("chunk_size", "5,10,5")),
            encoder_chunk_look_back=int(asr.settings.get("encoder_chunk_look_back", 4)),
            decoder_chunk_look_back=int(asr.settings.get("decoder_chunk_look_back", 1)),
            use_itn=str(asr.settings.get("use_itn", "true")) == "true",
            hotwords=str(asr.settings.get("hotwords", "")),
            language=str(asr.settings.get("language", "")),
            api_key=asr_secrets.get("api_key"),
            connect_timeout=float(asr.settings.get("timeout_seconds", 15)),
        )
    if tts.adapter_id == "openai-speech":
        tts_adapter: Any = openai.TTS(
            model=tts.model,
            voice=str(tts.settings.get("voice", "alloy")),
            base_url=tts.base_url,
            api_key=tts_secrets.get("api_key", "local"),
            response_format=str(tts.settings.get("response_format", "pcm")),
        )
    elif tts.adapter_id == "cosyvoice2":
        _, CosyVoice2TTS = _external_plugin_types()
        tts_adapter = CosyVoice2TTS(
            base_url=tts.base_url,
            model=tts.model,
            mode=str(tts.settings.get("mode", "sft")),
            speaker_id=str(tts.settings.get("speaker_id", "")),
            prompt_text=str(tts.settings.get("prompt_text", "")),
            prompt_audio_url=str(tts.settings.get("prompt_audio_url", "")),
            instruct_text=str(tts.settings.get("instruct_text", "")),
            sample_rate=int(tts.settings.get("sample_rate", 22050)),
            api_key=tts_secrets.get("api_key"),
            timeout=float(tts.settings.get("timeout_seconds", 15)),
            max_prompt_bytes=int(tts.settings.get("max_prompt_bytes", 10485760)),
            max_audio_bytes=int(tts.settings.get("max_audio_bytes", 20971520)),
        )
    else:
        raise ProviderContractError("incompatible_adapter", "unsupported realtime TTS adapter")
    return LiveKitProviders(
        stt=stt_adapter,
        llm=openai.LLM(**llm_kwargs),
        tts=tts_adapter,
    )


def _external_plugin_types() -> tuple[Any, Any]:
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
    return plugins.FunASRSTT, plugins.CosyVoice2TTS


def _chunk_size(value: object) -> tuple[int, int, int]:
    parts = tuple(int(part.strip()) for part in str(value).split(","))
    if len(parts) != 3:
        raise ProviderContractError("invalid_settings", "invalid FunASR chunk_size")
    return parts[0], parts[1], parts[2]
