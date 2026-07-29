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
        "funasr-streaming",
        Capability.ASR,
        "FunASR streaming",
        _COMMON_FIELDS
        + (
            FieldSchema("websocket_url", FieldKind.URL, "Realtime WebSocket URL", required=True),
            FieldSchema(
                "mode",
                FieldKind.SELECT,
                "Recognition mode",
                default="2pass",
                options=("online", "2pass"),
            ),
            FieldSchema("sample_rate", FieldKind.NUMBER, "Sample rate", default=16000),
            FieldSchema("chunk_size", FieldKind.TEXT, "Chunk size", default="5,10,5"),
            FieldSchema(
                "encoder_chunk_look_back", FieldKind.NUMBER, "Encoder look-back", default=4
            ),
            FieldSchema(
                "decoder_chunk_look_back", FieldKind.NUMBER, "Decoder look-back", default=1
            ),
            FieldSchema(
                "use_itn",
                FieldKind.SELECT,
                "Inverse text normalization",
                default="true",
                options=("true", "false"),
            ),
            FieldSchema("hotwords", FieldKind.TEXT, "Hotwords"),
            FieldSchema("language", FieldKind.TEXT, "Language"),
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
    AdapterDefinition(
        "cosyvoice2",
        Capability.TTS,
        "CosyVoice2",
        _COMMON_FIELDS
        + (
            FieldSchema(
                "mode",
                FieldKind.SELECT,
                "Synthesis mode",
                default="sft",
                options=("sft", "zero_shot", "cross_lingual", "instruct", "instruct2"),
            ),
            FieldSchema("speaker_id", FieldKind.TEXT, "Speaker ID"),
            FieldSchema("prompt_text", FieldKind.TEXT, "Prompt text"),
            FieldSchema("prompt_audio_url", FieldKind.URL, "Prompt audio URL"),
            FieldSchema("instruct_text", FieldKind.TEXT, "Instruction"),
            FieldSchema("sample_rate", FieldKind.NUMBER, "Sample rate", default=22050),
            FieldSchema(
                "max_prompt_bytes", FieldKind.NUMBER, "Maximum prompt bytes", default=10485760
            ),
            FieldSchema(
                "max_audio_bytes", FieldKind.NUMBER, "Maximum audio bytes", default=20971520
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
