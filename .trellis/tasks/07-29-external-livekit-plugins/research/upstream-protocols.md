# Upstream protocol research

## CoreWorxLab/local-livekit-plugins

- Uses a `src` package and direct subclasses of LiveKit `stt.STT` and `tts.TTS`.
- Its FasterWhisper and Piper implementations load models in the Agent process.
- It targets Python 3.10+ but pins an older LiveKit range and includes heavy model dependencies.
- Reusable pattern: small typed plugin classes and deterministic protocol-to-LiveKit event mapping.
- Rejected pattern: installing model engines, Torch, or CUDA into the Agent environment.

Source: <https://github.com/CoreWorxLab/local-livekit-plugins>

## FunASR

- Official realtime protocol sends a JSON start message, binary PCM frames, and
  `{"is_speaking": false}` to end input.
- Modes are `online`, `offline`, and `2pass`; result modes include `2pass-online` and
  `2pass-offline`.
- Start fields include `wav_name`, `wav_format`, `audio_fs`, `chunk_size`, encoder/decoder
  look-back, hotwords, and ITN.
- Official `examples/openai_api` separately exposes `/v1/audio/transcriptions` for batch tests.

Sources:

- <https://github.com/modelscope/FunASR/blob/master/runtime/docs/websocket_protocol.md>
- <https://github.com/modelscope/FunASR/tree/master/examples/openai_api>

## CosyVoice2

- Official `runtime/python/fastapi/server.py` exposes POST/GET endpoints:
  `/inference_sft`, `/inference_zero_shot`, `/inference_cross_lingual`,
  `/inference_instruct`, and `/inference_instruct2`.
- Requests use multipart form data. Zero-shot/cross-lingual/instruct2 requests include prompt audio.
- Responses stream raw signed 16-bit PCM bytes and do not provide an OpenAI response envelope or
  audio metadata.
- The official example defaults to the `iic/CosyVoice2-0.5B` model and the client saves output at
  22050 Hz.

Sources:

- <https://github.com/FunAudioLLM/CosyVoice/blob/main/runtime/python/fastapi/server.py>
- <https://github.com/FunAudioLLM/CosyVoice/blob/main/runtime/python/fastapi/client.py>

## Local framework evidence

- `src/evatar_framework/__init__.py` is a deliberately lightweight public surface.
- `tests/test_public_api.py` prohibits loading LiveKit during `import evatar_framework`.
- `.trellis/spec/backend/livekit-voice-contracts.md` requires external model processes, static
  adapter registration, and one internal AgentSession.
- `providers/registry.py` already drives provider forms through static field schemas.
- `integrations/livekit/providers.py` is the private composition point where optional plugin classes
  can be constructed without exposing them through public DTOs or top-level imports.
