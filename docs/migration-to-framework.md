# Migration To Remote Providers

This pre-release change removes model-service deployment from EvatarFramework.

## Required Changes

1. Run ASR, LLM, and TTS services independently or use hosted providers.
2. Install the framework with `python -m pip install -e ".[runtime]"`.
3. Start LiveKit, the Agent, and the Web service.
4. Open the localhost console and create provider instances using their URLs,
   model IDs, and credentials.
5. Test the connections and select one enabled default per capability.

When using local sherpa-onnx STT or MeloTTS ONNX, install the adapter package:

```powershell
git clone https://github.com/akkoaya/EvatarFramework-plugins.git
python -m pip install -e EvatarFramework-plugins
```

Sherpa-onnx STT and MeloTTS are not services: they load configured model files in the
Agent Worker and run ONNX inference on CPU. Do not install the full PyTorch MeloTTS
package for this path.

Old environment variables such as `EVATAR_FRAMEWORK_ASR_URL`,
`EVATAR_FRAMEWORK_LLM_URL`, `EVATAR_FRAMEWORK_TTS_URL`, model directories,
manifest paths, and worker-specific settings no longer configure the Agent.
Provider configuration now lives in `providers.sqlite3`; credentials are stored
as authenticated encrypted envelopes.

Existing ignored model files and third-party checkouts are not deleted by this
migration. A prior Git revision can still use them, but the current Compose
stack starts only LiveKit, Agent, and Web.

Configuration changes apply to new Agent jobs. Active sessions do not hot-swap
providers.
