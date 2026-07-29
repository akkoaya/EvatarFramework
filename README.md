# Evatar Voice Foundation

This repository contains the local-first voice foundation for a LiveKit-based
digital human. The core slice runs without a GPU or LiveKit server: settings,
structured logging, 10 ms audio contracts, wake/session state, SQLite memory,
speaker-store persistence, typed AgentSession event projections, and tests.

## Development

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
```

Optional runtime dependencies are installed with `.[runtime]`. Prepare the
immutable model artifacts into the repository's ignored `models/` directory
before starting Compose. This is the only step permitted to download model
data; it writes the runtime lock that Compose verifies before any worker starts.

```powershell
python -m pip install -e ".[models]"
python -m evatar.prepare_models
```

The command shows live per-file progress including resumed bytes, total size,
percentage, transfer speed, and ETA. Existing `.part` files are resumed with an
HTTP Range request; checksum verification and extraction are reported as
separate stages so the command does not appear stalled after a download.

The default Qwen source is the pinned AutoRound W4A16 repository
`kaitchup/Qwen3.5-4B-autoround-W4A16`. It is compatible with the official
vLLM runtime and is prepared as a fixed multi-file snapshot under
`models\qwen3.5-4b-autoround`. CosyVoice uses ModelScope. The sherpa-onnx
Paraformer archive remains on its upstream release because the ModelScope
FunASR Paraformer is not compatible with this project's sherpa-onnx runtime.

ModelScope exposes CosyVoice through its `master` branch rather than an
immutable Git commit. The checked-in manifest records that source branch while
the generated `runtime-lock.json` pins the downloaded required files by
SHA-256. Do not reuse an old lock after downloading a changed ModelScope
snapshot; regenerate it with `python -m evatar.models lock`.
ModelScope's temporary cache is placed under `models\_modelscope-cache`, never
under the Windows C: drive.

CosyVoice2-0.5B does not ship a usable zero-shot prompt WAV. Before starting
the TTS container, place one authorized fixed-voice 16 kHz mono WAV at
`models\voice\prompt.wav` and set its exact transcript in
`EVATAR_TTS_PROMPT_TEXT`. This file is ignored by Git and is not included in
the downloaded CosyVoice model package.

If automatic preparation is interrupted, rerun `python -m evatar.prepare_models
--components llm`; it resumes each AutoRound Safetensors shard through HTTP
Range requests and verifies the pinned artifact sizes and hashes before the
runtime lock is written. Download CosyVoice2-0.5B into
`models\cosyvoice2-0.5b` with:

```powershell
modelscope download `
  --model iic/CosyVoice2-0.5B `
  --revision master `
  --local_dir models\cosyvoice2-0.5b
```

Then generate and verify the lock required by Compose:

```powershell
python -m evatar.models lock `
  --model-dir models `
  --manifest models\manifest.json `
  --output models\runtime-lock.json
python -m evatar.models verify `
  --model-dir models `
  --lock models\runtime-lock.json `
  --manifest models\manifest.json
```

Partial `.part` files are rejected. `model-check` intentionally prevents the
model workers from starting until every locked artifact is complete.

## Local model services

The default development path runs CosyVoice2 and Ollama directly on Windows.
Docker Compose remains available as an optional deployment path. The local TTS
uses the `CosyVoice2` Conda environment and the pinned source checkout under
`third_party\CosyVoice`:

```powershell
$env:PYTHONPATH = "$PWD\src;$PWD\third_party\CosyVoice;$PWD\third_party\CosyVoice\third_party\Matcha-TTS"
$env:EVATAR_TTS_MODEL_DIR = "$PWD\models\cosyvoice2-0.5b"
$env:EVATAR_TTS_PROMPT_WAV = "$PWD\models\voice\prompt.wav"
$env:EVATAR_TTS_PROMPT_TEXT = "希望你以后能够做的比我还好呦。"
$env:EVATAR_TTS_VOICE = "fixed"
conda run --no-capture-output -n CosyVoice2 python -m uvicorn `
  evatar.cosyvoice_worker:app --host 127.0.0.1 --port 9002
```

Ollama exposes its OpenAI-compatible endpoint at
`http://127.0.0.1:11434/v1`. The default Agent settings use model
`qwen3.5:4b` with `reasoning_effort=none`; disabling the reasoning stream is
required so short voice responses are returned as assistant content instead
of consuming the completion budget as hidden reasoning. Install or pull it
before starting the Agent:

```powershell
ollama pull qwen3.5:4b
```

Set `EVATAR_LLM_URL` and `EVATAR_LLM_MODEL` to use another Ollama model.

Copy `.env.example` to `.env` if the D:/ defaults need changing, then start the
optional Compose browser deployment:

```powershell
docker compose -f deploy/livekit/docker-compose.yml up --build --wait
```

The browser client is then available at `http://127.0.0.1:8000`. Paraformer is
an internal CPU-only streaming WebSocket worker; CosyVoice and the official
`vllm/vllm-openai:v0.26.0` image stay
on the private Compose network behind their LiveKit adapters. Override their
private service URLs and model names through `EVATAR_ASR_*`, `EVATAR_TTS_*`,
and `EVATAR_LLM_*` settings only for non-Compose development.

LiveKit `AgentSession` is the sole conversation executor. Its state callbacks
drive idle sleep, turn completion, interruption, and the typed events exposed
for future avatar consumers. The browser and native wake gates only decide when
audio may enter that session. Projected events are published as reliable LiveKit
data messages on `evatar.session.events`; they contain lifecycle metadata but no
raw audio or full transcript.

Download the selected wake model once while preparing the offline image:

```powershell
python -m evatar.models download-wake --name hey_jarvis
```

The browser publishes one microphone track with Chromium echo cancellation,
noise suppression, and automatic gain control.

The native gateway is not a passthrough fallback. Prepare the immutable official
WebRTC checkout and build artifact first:

```powershell
native/audio_gateway/bootstrap-webrtc.ps1 -SourceRoot C:\src\webrtc
cmake -S native/audio_gateway -B native/audio_gateway/build -G Ninja `
  -DEVATAR_WITH_WEBRTC=ON `
  -DWEBRTC_APM_INCLUDE_DIR=C:\src\webrtc `
  -DWEBRTC_APM_LIBRARY=C:\path\from\bootstrap\audio_processing.lib
cmake --build native/audio_gateway/build
```

The checkout must match `native/audio_gateway/webrtc-apm.lock.json` exactly.
The bootstrap never resolves a floating revision. Set `EVATAR_NATIVE_AUDIO_ENABLED=true`,
`EVATAR_NATIVE_CAPTURE_ENDPOINT_ID`, and `EVATAR_NATIVE_RENDER_ENDPOINT_ID` to
immutable Windows endpoint IDs. Native mode rejects partial configuration and
must never substitute the current default device.

List the active immutable endpoint IDs with:

```powershell
native/audio_gateway/build-msvc/audio_gateway.exe --list-devices
```

After building APM and the gateway, `deploy/windows/start.ps1` starts the
gateway and `python -m evatar.native_client` when native audio is enabled. The
native participant joins as `appliance-audio`, performs openWakeWord detection
locally, publishes only while awake, and renders only an Agent participant's
audio. Capture, render, and control use three ACL-restricted named pipes.

Generate an offline acoustic report from aligned 48 kHz mono PCM16 fixtures:

```powershell
native/audio_gateway/build-msvc/apm_fixture.exe fixtures/far.wav `
  fixtures/capture.wav fixtures/processed.wav apm-report.json 80
python -m evatar.acoustic --capture fixtures/capture.wav `
  --output fixtures/processed.wav --near-end fixtures/near.wav `
  --report acoustic-report.json
```

Reports follow `native/audio_gateway/acoustic-report.schema.json`. Fixture
targets are ERLE >= 20 dB, stationary-noise reduction >= 8 dB, near-end
attenuation <= 3 dB during double-talk, output RMS -20 +/- 3 dBFS, and output
peak <= -1 dBFS. These fixture results do not replace target-room qualification.

On the target appliance, run the default two-hour queue/IPC soak and retain its
JSON report:

```powershell
python -m evatar.native_soak --duration-seconds 7200 --report native-soak.json
```

## Current native prerequisite

Install the Visual Studio 2022 C++ workload before configuring
`native/audio_gateway`. The Python and browser layers are fully testable without
it; the gateway refuses to run until a pinned WebRTC APM checkout is supplied.

Protocol, frame assembly, queue pressure, epoch recovery, WASAPI compilation,
and fail-closed startup are covered without audio hardware. The production path
opens only the configured endpoints, submits scheduled render frames to WebRTC
APM before capture processing, and rebuilds device/APM state after invalidation.
Real acoustic ERLE, delay, drift, double-talk, endpoint-loss recovery, and
long-duration stability still require the target appliance and remain release
gates.
