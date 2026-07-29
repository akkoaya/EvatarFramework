# Design: remote FunASR and CosyVoice2 LiveKit plugins

## Architecture

```text
Application / browser
  -> EvatarFramework REST, provider schema, session events and commands
      -> ProviderService (Evatar-owned records and encrypted secrets)
          -> private runtime resolver
              -> evatar_framework_plugins.FunASRSTT -> FunASR WebSocket service
              -> LiveKit OpenAI LLM adapter          -> Ollama OpenAI endpoint
              -> evatar_framework_plugins.CosyVoice2TTS -> CosyVoice2 HTTP service
      -> private LiveKit AgentSession orchestration
```

The plugin repository contains LiveKit-facing classes because that is its integration purpose. The
main framework never re-exports them. Applications configure and run EvatarFramework only.

## Plugin Repository Layout

```text
EvatarFramework-plugins/
  pyproject.toml
  README.md
  src/evatar_framework_plugins/
    __init__.py
    funasr.py
    cosyvoice2.py
    _http.py
  tests/
    test_funasr.py
    test_cosyvoice2.py
    test_dependencies.py
```

The base install contains `livekit-agents`, `websockets`, and `httpx`. There are no model-runtime
extras. Public plugin constructors are typed and validate configuration before network activity.

## FunASR Contract

`FunASRSTT` declares streaming and interim-result capabilities. Each `RecognizeStream` opens one
WebSocket connection and sends:

1. A JSON start document containing official fields: `mode`, `wav_name`, `wav_format=pcm`,
   `is_speaking=true`, `audio_fs`, chunk sizes/look-back, hotwords, and ITN.
2. PCM bytes from LiveKit audio frames. LiveKit performs sample-rate normalization through the
   stream's requested sample rate.
3. `{"is_speaking": false}` when input ends.

The receive loop parses bounded JSON text messages. `online` and `2pass-online` produce interim
events; `offline`, `2pass-offline`, or the terminal response produces final events. Empty text is
ignored. Protocol, connection, timeout, and cancellation handling is isolated in this package.

`_recognize_impl` feeds a finite buffer through the same stream and returns the last final result,
so no second vendor protocol implementation is needed.

## CosyVoice2 Contract

`CosyVoice2TTS.synthesize()` returns a LiveKit chunked stream. `_run()` POSTs multipart form data to
one of the official endpoints and iterates response bytes:

| Mode | Endpoint | Required settings |
| --- | --- | --- |
| `sft` | `/inference_sft` | `speaker_id` |
| `zero_shot` | `/inference_zero_shot` | `prompt_text`, `prompt_audio_url` |
| `cross_lingual` | `/inference_cross_lingual` | `prompt_audio_url` |
| `instruct` | `/inference_instruct` | `speaker_id`, `instruct_text` |
| `instruct2` | `/inference_instruct2` | `prompt_audio_url`, `instruct_text` |

Prompt audio is fetched once per plugin instance through a bounded HTTP client and cached in memory;
redirects are disabled and maximum size is enforced. The synthesis response is raw signed 16-bit
little-endian mono PCM at the configured sample rate. The emitter receives chunks incrementally and
never wraps them in WAV headers.

## Main Framework Changes

The provider registry gains static definitions for `funasr-streaming` and `cosyvoice2`. Fields use
the existing schema primitives so the React form remains schema-driven. Conditional requirements
are validated by a code-owned validator selected by adapter ID.

The private provider resolver branches on adapter IDs:

- `funasr-streaming` -> optional import and construct `FunASRSTT`.
- `remote-streaming-asr` -> existing compatibility adapter.
- `cosyvoice2` -> optional import and construct `CosyVoice2TTS`.
- OpenAI adapter IDs -> existing official LiveKit OpenAI implementations.

No module path, class name, or entry point comes from user configuration. Resolution results stay
private and are passed directly to the internal AgentSession construction.

Diagnostics dispatch by adapter ID. OpenAI protocols retain the existing bounded client. FunASR
batch tests continue through its OpenAI-compatible `base_url`; CosyVoice2 tests use a small internal
protocol client from the plugin package and return only Evatar-owned timing/audio metadata.

## Compatibility And Migration

- Existing provider rows and adapter IDs remain valid.
- Database schema does not change; new settings are stored in the existing JSON field.
- The plugin package is optional until a new vendor adapter is selected.
- Missing plugin installation fails during test/resolution with an actionable install command, not
  during top-level framework import.
- Active jobs do not change providers; new jobs resolve current defaults.

## Security And Operations

- API keys are passed as bearer headers only when configured and remain encrypted at rest.
- URL validation, disabled redirects, timeouts, message/response limits, and secret-free errors are
  enforced at the owning boundary.
- Neither repository starts model processes. Documentation links to official upstream startup
  commands and clearly labels them as separate terminals/environments.

## Rollback

The repositories are independently committed. The main-framework commit can be reverted while the
plugin repository remains harmless and independently testable. New adapter rows are additive; after
rollback they become unsupported rather than corrupting existing provider data.
