from __future__ import annotations

from .contracts import AdapterDefinition, Capability, FieldKind, FieldSchema, ProviderContractError

_COMMON_FIELDS = (
    FieldSchema("api_key", FieldKind.SECRET, "API key"),
    FieldSchema("timeout_seconds", FieldKind.NUMBER, "Timeout (seconds)", default=15),
)

ADAPTERS: tuple[AdapterDefinition, ...] = (
    AdapterDefinition(
        "openai-transcription",
        Capability.ASR,
        "OpenAI-compatible transcription",
        _COMMON_FIELDS + (FieldSchema("language", FieldKind.TEXT, "Language"),),
    ),
    AdapterDefinition(
        "remote-streaming-asr",
        Capability.ASR,
        "Remote streaming ASR",
        _COMMON_FIELDS
        + (
            FieldSchema("websocket_url", FieldKind.URL, "Streaming WebSocket URL", required=True),
            FieldSchema("sample_rate", FieldKind.NUMBER, "Sample rate", default=16000),
        ),
        supports_streaming=True,
    ),
    AdapterDefinition(
        "openai-chat",
        Capability.LLM,
        "OpenAI-compatible chat",
        _COMMON_FIELDS
        + (
            FieldSchema("temperature", FieldKind.NUMBER, "Temperature", default=0.7),
            FieldSchema(
                "reasoning_effort",
                FieldKind.SELECT,
                "Reasoning effort",
                options=("none", "low", "medium", "high"),
                default="none",
            ),
        ),
        supports_streaming=True,
    ),
    AdapterDefinition(
        "openai-speech",
        Capability.TTS,
        "OpenAI-compatible speech",
        _COMMON_FIELDS
        + (
            FieldSchema("voice", FieldKind.TEXT, "Voice", required=True, default="alloy"),
            FieldSchema(
                "response_format",
                FieldKind.SELECT,
                "Response format",
                options=("mp3", "opus", "aac", "flac", "wav", "pcm"),
                default="mp3",
            ),
        ),
    ),
)

_BY_ID = {adapter.id: adapter for adapter in ADAPTERS}


def get_adapter(adapter_id: str) -> AdapterDefinition:
    try:
        return _BY_ID[adapter_id]
    except KeyError as exc:
        raise ProviderContractError(
            "unknown_adapter", f"unsupported adapter: {adapter_id}"
        ) from exc


def validate_adapter(adapter_id: str, capability: Capability) -> AdapterDefinition:
    adapter = get_adapter(adapter_id)
    if adapter.capability is not capability:
        raise ProviderContractError(
            "incompatible_adapter", f"{adapter_id} does not support {capability.value}"
        )
    return adapter
