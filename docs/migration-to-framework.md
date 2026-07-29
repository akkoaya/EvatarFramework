# Migration To Remote Providers

This pre-release change removes model deployment from EvatarFramework. Local
Paraformer and CosyVoice workers, model preparation/locking, model-specific
Dockerfiles, and the bundled vLLM service are no longer supported.

## Required Changes

1. Run ASR, LLM, and TTS services independently or use hosted providers.
2. Install the framework with `python -m pip install -e ".[runtime]"`.
3. Start LiveKit, the Agent, and the Web service.
4. Open the localhost console and create provider instances using their URLs,
   model IDs, and credentials.
5. Test the connections and select one enabled default per capability.

When using the official FunASR WebSocket or CosyVoice2 FastAPI protocols, install the sibling
adapter package separately:

```powershell
python -m pip install -e D:\Project\MyProject\EvatarFramework-plugins
```

This package contains protocol adapters only. The FunASR and CosyVoice2 services still run in their
own environments and are configured by URL in the EvatarFramework console.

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
