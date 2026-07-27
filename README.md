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

Optional runtime dependencies are installed with `.[runtime]`. Start local
LiveKit under WSL2 with:

```powershell
docker compose -f deploy/livekit/docker-compose.yml up -d
```

Build the localhost browser client and start the API:

```powershell
cd web
npm install
npm run build
cd ..
python -m uvicorn evatar.web_app:app --host 127.0.0.1 --port 8000
```

Run the LiveKit worker with `python -m evatar.agent dev`. The default model
workers must expose OpenAI-compatible endpoints on localhost: sherpa-onnx STT
at port 9001, CosyVoice TTS at port 9002, and llama.cpp at port 8080. Override
their URLs and model names through `EVATAR_ASR_*`, `EVATAR_TTS_*`, and
`EVATAR_LLM_*` settings.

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

The browser client is available at `http://127.0.0.1:8000`. It publishes audio
with Chromium echo cancellation, noise suppression, and automatic gain control.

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
