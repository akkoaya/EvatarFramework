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
        "sherpa-onnx-streaming",
        Capability.ASR,
        "Sherpa ONNX streaming (local CPU)",
        (
            FieldSchema("tokens_path", FieldKind.TEXT, "Tokens path", required=True),
            FieldSchema("encoder_path", FieldKind.TEXT, "Encoder ONNX path", required=True),
            FieldSchema("decoder_path", FieldKind.TEXT, "Decoder ONNX path", required=True),
            FieldSchema("joiner_path", FieldKind.TEXT, "Joiner ONNX path", required=True),
            FieldSchema(
                "model_type",
                FieldKind.SELECT,
                "Sherpa model type",
                default="zipformer",
                options=("zipformer", "zipformer2", "conformer", "lstm"),
            ),
            FieldSchema("sample_rate", FieldKind.NUMBER, "Sample rate", default=16000),
            FieldSchema("feature_dim", FieldKind.NUMBER, "Feature dimension", default=80),
            FieldSchema("num_threads", FieldKind.NUMBER, "CPU threads", default=2),
            FieldSchema(
                "decoding_method",
                FieldKind.SELECT,
                "Decoding method",
                default="greedy_search",
                options=("greedy_search", "modified_beam_search"),
            ),
            FieldSchema("max_active_paths", FieldKind.NUMBER, "Maximum active paths", default=4),
            FieldSchema("endpoint_silence", FieldKind.NUMBER, "Finalization silence", default=0.8),
            FieldSchema("min_rms", FieldKind.NUMBER, "Minimum input RMS", default=0.01),
            FieldSchema(
                "min_speech_duration",
                FieldKind.NUMBER,
                "Minimum voiced duration",
                default=0.1,
            ),
            FieldSchema("pre_roll_duration", FieldKind.NUMBER, "Speech pre-roll", default=0.2),
            FieldSchema("language", FieldKind.TEXT, "Language", default="zh"),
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
        "piper",
        Capability.TTS,
        "Piper (local CPU)",
        (
            FieldSchema("model_path", FieldKind.TEXT, "ONNX model path", required=True),
            FieldSchema("config_path", FieldKind.TEXT, "Voice config path"),
            FieldSchema("speed", FieldKind.NUMBER, "Speech speed", default=1.0),
            FieldSchema("volume", FieldKind.NUMBER, "Volume", default=1.0),
            FieldSchema("noise_scale", FieldKind.NUMBER, "Noise scale", default=0.667),
            FieldSchema("noise_w", FieldKind.NUMBER, "Phoneme width noise", default=0.8),
            FieldSchema("speaker_id", FieldKind.TEXT, "Speaker ID"),
            FieldSchema(
                "max_audio_bytes", FieldKind.NUMBER, "Maximum audio bytes", default=20971520
            ),
        ),
    ),
    AdapterDefinition(
        "sherpa-melo-tts",
        Capability.TTS,
        "MeloTTS ONNX (local CPU)",
        (
            FieldSchema("model_path", FieldKind.TEXT, "VITS ONNX model path", required=True),
            FieldSchema("lexicon_path", FieldKind.TEXT, "Lexicon path", required=True),
            FieldSchema("tokens_path", FieldKind.TEXT, "Tokens path", required=True),
            FieldSchema("date_fst", FieldKind.TEXT, "Date rule FST", required=True),
            FieldSchema("number_fst", FieldKind.TEXT, "Number rule FST", required=True),
            FieldSchema("phone_fst", FieldKind.TEXT, "Phone rule FST", required=True),
            FieldSchema("num_threads", FieldKind.NUMBER, "CPU threads", default=2),
            FieldSchema("sid", FieldKind.NUMBER, "Speaker ID", default=0),
            FieldSchema("speed", FieldKind.NUMBER, "Speech speed", default=1.0),
            FieldSchema("noise_scale", FieldKind.NUMBER, "Noise scale", default=0.667),
            FieldSchema("noise_scale_w", FieldKind.NUMBER, "Noise width scale", default=0.8),
            FieldSchema("max_chunk_chars", FieldKind.NUMBER, "Maximum TTS chunk characters", default=32),
            FieldSchema(
                "max_audio_bytes", FieldKind.NUMBER, "Maximum audio bytes", default=20971520
            ),
        ),
    ),
)

_BY_ID = {adapter.id: adapter for adapter in ADAPTERS}
_EXTERNAL: dict[str, AdapterDefinition] = {}


def register_adapter(adapter: AdapterDefinition) -> None:
    """Register an application-owned adapter without mutating framework globals implicitly."""
    if adapter.id in _BY_ID or adapter.id in _EXTERNAL:
        raise ProviderContractError("adapter_conflict", f"adapter is already registered: {adapter.id}")
    _EXTERNAL[adapter.id] = adapter


def iter_adapters() -> tuple[AdapterDefinition, ...]:
    return ADAPTERS + tuple(_EXTERNAL.values())


def get_adapter(adapter_id: str) -> AdapterDefinition:
    try:
        return _BY_ID.get(adapter_id) or _EXTERNAL[adapter_id]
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
