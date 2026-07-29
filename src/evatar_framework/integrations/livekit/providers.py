from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...providers.contracts import Capability, ProviderContractError
from ...providers.service import ProviderService


@dataclass(frozen=True)
class LiveKitProviders:
    stt: Any
    llm: Any
    tts: Any


def resolve_livekit_providers(service: ProviderService) -> LiveKitProviders:
    try:
        from livekit.plugins import openai
    except ImportError as exc:
        raise RuntimeError("livekit OpenAI plugin is required") from exc
    from .remote_stt import RemoteStreamingSTT

    asr, asr_secrets = service.resolve_default(Capability.ASR)
    llm, llm_secrets = service.resolve_default(Capability.LLM)
    tts, tts_secrets = service.resolve_default(Capability.TTS)
    if asr.adapter_id != "remote-streaming-asr":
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
    if reasoning and reasoning != "none":
        llm_kwargs["reasoning_effort"] = reasoning
    return LiveKitProviders(
        stt=RemoteStreamingSTT(
            websocket_url=websocket_url,
            model=asr.model,
            sample_rate=int(asr.settings.get("sample_rate", 16000)),
            api_key=asr_secrets.get("api_key"),
        ),
        llm=openai.LLM(**llm_kwargs),
        tts=openai.TTS(
            model=tts.model,
            voice=str(tts.settings.get("voice", "alloy")),
            base_url=tts.base_url,
            api_key=tts_secrets.get("api_key", "local"),
            response_format=str(tts.settings.get("response_format", "pcm")),
        ),
    )
