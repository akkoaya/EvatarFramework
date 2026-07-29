import importlib
import json
import struct
import time
from collections.abc import AsyncIterator
from typing import Any

from ..core.config import Settings
from ..providers.adapters import OpenAICompatibleClient, ProviderRequestError
from ..providers.contracts import Capability, ProviderContractError, ProviderError, ProviderWrite
from ..providers.secrets import AESGCMSecretStore, load_master_key
from ..providers.service import ProviderService
from ..providers.store import ProviderStore


def create_provider_service(settings: Settings) -> ProviderService:
    settings.ensure_data_dir()
    key = load_master_key(settings.provider_secret_key_path())
    return ProviderService(ProviderStore(settings.provider_database_path()), AESGCMSecretStore(key))


def create_provider_router(settings: Settings, service: ProviderService | None = None) -> Any:
    try:
        from fastapi import APIRouter, File, HTTPException, UploadFile
        from fastapi.responses import Response, StreamingResponse
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("fastapi is required for provider APIs") from exc

    providers = service or create_provider_service(settings)
    client = OpenAICompatibleClient(
        timeout_seconds=settings.provider_timeout_seconds,
        max_response_bytes=settings.provider_max_response_bytes,
    )
    router = APIRouter(prefix="/api")

    class ProviderRequest(BaseModel):
        capability: Capability
        adapter: str = Field(min_length=1, max_length=128)
        name: str = Field(min_length=1, max_length=128)
        base_url: str = Field(min_length=1, max_length=2048)
        model: str = Field(min_length=1, max_length=256)
        settings: dict[str, Any] = Field(default_factory=dict)
        secrets: dict[str, str] = Field(default_factory=dict)
        enabled: bool = True
        is_default: bool = False

    class LLMTestRequest(BaseModel):
        provider_id: str
        system: str = Field(default="", max_length=20_000)
        user: str = Field(min_length=1, max_length=100_000)
        stream: bool = True

    class TTSTestRequest(BaseModel):
        provider_id: str
        text: str = Field(min_length=1, max_length=20_000)

    def write(request: ProviderRequest) -> ProviderWrite:
        return ProviderWrite(
            capability=request.capability,
            adapter_id=request.adapter,
            display_name=request.name,
            base_url=request.base_url,
            model=request.model,
            settings=request.settings,
            credentials=request.secrets,
            enabled=request.enabled,
            is_default=request.is_default,
        )

    def contract_error(exc: ProviderContractError) -> HTTPException:
        status = (
            404
            if exc.code == "provider_not_found"
            else 409
            if exc.code in {"provider_disabled", "default_not_configured"}
            else 422
        )
        return HTTPException(
            status_code=status, detail={"code": exc.code, "message": str(exc), "retryable": False}
        )

    def request_error(exc: ProviderRequestError) -> HTTPException:
        return HTTPException(status_code=502, detail=_error_payload(exc))

    @router.get("/providers/schema")
    def schema() -> dict[str, Any]:
        return providers.schema()

    @router.get("/providers")
    def list_providers(capability: Capability | None = None) -> dict[str, Any]:
        return {"items": [providers.public(item) for item in providers.store.list(capability)]}

    @router.post("/providers", status_code=201)
    def create_provider(request: ProviderRequest) -> dict[str, Any]:
        try:
            return providers.public(providers.create(write(request)))
        except ProviderContractError as exc:
            raise contract_error(exc) from exc

    @router.get("/providers/{provider_id}")
    def get_provider(provider_id: str) -> dict[str, Any]:
        try:
            return providers.public(providers.require(provider_id))
        except ProviderContractError as exc:
            raise contract_error(exc) from exc

    @router.put("/providers/{provider_id}")
    def update_provider(provider_id: str, request: ProviderRequest) -> dict[str, Any]:
        try:
            return providers.public(providers.update(provider_id, write(request)))
        except ProviderContractError as exc:
            raise contract_error(exc) from exc

    @router.delete("/providers/{provider_id}")
    def delete_provider(provider_id: str) -> dict[str, bool]:
        if not providers.store.delete(provider_id):
            raise HTTPException(
                status_code=404,
                detail={
                    "code": "provider_not_found",
                    "message": "provider not found",
                    "retryable": False,
                },
            )
        return {"deleted": True}

    @router.put("/providers/{provider_id}/default")
    def set_default(provider_id: str) -> dict[str, Any]:
        try:
            return providers.public(providers.set_default(provider_id))
        except ProviderContractError as exc:
            raise contract_error(exc) from exc

    @router.get("/capabilities")
    def capabilities() -> dict[str, Any]:
        items = []
        for capability in Capability:
            default = providers.store.get_default(capability)
            items.append(
                {
                    "capability": capability.value,
                    "configured": default is not None,
                    "default_provider_id": default.id if default else None,
                    "default_provider_name": default.display_name if default else None,
                }
            )
        return {"items": items}

    @router.post("/providers/{provider_id}/test")
    async def test_provider(provider_id: str) -> dict[str, Any]:
        try:
            provider = providers.require(provider_id)
            if not provider.enabled:
                raise ProviderContractError(
                    "provider_disabled", "disabled providers cannot be tested"
                )
            credentials = providers.secrets.decrypt(provider.id, provider.secret_envelope)
            started = time.perf_counter()
            if provider.capability is Capability.ASR:
                result = await client.transcribe(provider, credentials, _silent_wav())
                output: dict[str, Any] = {"transcript": result.transcript}
            elif provider.capability is Capability.LLM:
                response = await client.chat(
                    provider, credentials, [{"role": "user", "content": "Reply with OK."}]
                )
                output = response if isinstance(response, dict) else {}
            else:
                if provider.adapter_id == "cosyvoice2":
                    audio = await _cosyvoice_audio(
                        provider, credentials, "Connection test", settings.provider_max_response_bytes
                    )
                    output = {"content_type": "audio/pcm", "bytes": len(audio)}
                else:
                    result_tts = await client.synthesize(provider, credentials, "Connection test")
                    output = {
                        "content_type": result_tts.content_type,
                        "bytes": len(result_tts.audio),
                    }
            return {
                "ok": True,
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                "output": output,
            }
        except ProviderContractError as exc:
            raise contract_error(exc) from exc
        except ProviderRequestError as exc:
            raise request_error(exc) from exc

    @router.post("/tests/asr")
    async def test_asr(
        provider_id: str,
        audio: UploadFile = File(...),  # noqa: B008
    ) -> dict[str, Any]:
        try:
            provider, credentials = _resolve(providers, provider_id, Capability.ASR)
            payload = await audio.read(settings.provider_max_response_bytes + 1)
            if not payload or len(payload) > settings.provider_max_response_bytes:
                raise ProviderContractError(
                    "invalid_audio", "audio is empty or exceeds the size limit"
                )
            result = await client.transcribe(
                provider,
                credentials,
                payload,
                filename=audio.filename or "audio",
                content_type=audio.content_type or "application/octet-stream",
            )
            return {
                "transcript": result.transcript,
                "timing": {"total_ms": round(result.total_ms, 2)},
            }
        except ProviderContractError as exc:
            raise contract_error(exc) from exc
        except ProviderRequestError as exc:
            raise request_error(exc) from exc

    @router.post("/tests/llm")
    async def test_llm(request: LLMTestRequest) -> Any:
        try:
            provider, credentials = _resolve(providers, request.provider_id, Capability.LLM)
            messages = []
            if request.system:
                messages.append({"role": "system", "content": request.system})
            messages.append({"role": "user", "content": request.user})
            if not request.stream:
                started = time.perf_counter()
                result = await client.chat(provider, credentials, messages)
                if not isinstance(result, dict):
                    raise ProviderRequestError(
                        ProviderError(
                            "malformed_response", "provider returned an invalid chat response"
                        )
                    )
                return {
                    **result,
                    "timing": {"total_ms": round((time.perf_counter() - started) * 1000, 2)},
                }
            stream = await client.chat(provider, credentials, messages, stream=True)
            assert not isinstance(stream, dict)
            return StreamingResponse(_llm_events(stream), media_type="application/x-ndjson")
        except ProviderContractError as exc:
            raise contract_error(exc) from exc
        except ProviderRequestError as exc:
            raise request_error(exc) from exc

    @router.post("/tests/tts")
    async def test_tts(request: TTSTestRequest) -> Any:
        try:
            provider, credentials = _resolve(providers, request.provider_id, Capability.TTS)
            if provider.adapter_id == "cosyvoice2":
                started = time.perf_counter()
                audio = await _cosyvoice_audio(
                    provider, credentials, request.text, settings.provider_max_response_bytes
                )
                total_ms = (time.perf_counter() - started) * 1000
                content_type = "audio/pcm"
            else:
                result = await client.synthesize(provider, credentials, request.text)
                audio = result.audio
                total_ms = result.total_ms
                content_type = result.content_type
            return Response(
                audio,
                media_type=content_type,
                headers={
                    "X-Evatar-Total-Ms": f"{total_ms:.2f}",
                    "X-Evatar-Audio-Bytes": str(len(audio)),
                },
            )
        except ProviderContractError as exc:
            raise contract_error(exc) from exc
        except ProviderRequestError as exc:
            raise request_error(exc) from exc

    return router


def _resolve(
    service: ProviderService, provider_id: str, capability: Capability
) -> tuple[Any, dict[str, str]]:
    provider = service.require(provider_id)
    if provider.capability is not capability:
        raise ProviderContractError(
            "capability_mismatch", f"provider is not configured for {capability.value}"
        )
    if not provider.enabled:
        raise ProviderContractError("provider_disabled", "disabled providers cannot be tested")
    return provider, service.secrets.decrypt(provider.id, provider.secret_envelope)


async def _llm_events(stream: AsyncIterator[str]) -> AsyncIterator[bytes]:
    started = time.perf_counter()
    first: float | None = None
    try:
        async for token in stream:
            if first is None:
                first = (time.perf_counter() - started) * 1000
            yield (json.dumps({"type": "token", "text": token}) + "\n").encode()
        yield (
            json.dumps(
                {
                    "type": "done",
                    "timing": {
                        "first_token_ms": round(first, 2) if first is not None else None,
                        "total_ms": round((time.perf_counter() - started) * 1000, 2),
                    },
                }
            )
            + "\n"
        ).encode()
    except ProviderRequestError as exc:
        yield (json.dumps({"type": "error", "error": _error_payload(exc)}) + "\n").encode()


def _error_payload(exc: ProviderRequestError) -> dict[str, Any]:
    error = exc.error
    return {
        "code": error.code,
        "message": error.message,
        "retryable": error.retryable,
        "status_code": error.status_code,
    }


async def _cosyvoice_audio(
    provider: Any, credentials: dict[str, str], text: str, max_audio_bytes: int
) -> bytes:
    try:
        plugins = importlib.import_module("evatar_framework_plugins")
    except ModuleNotFoundError as exc:
        if exc.name != "evatar_framework_plugins":
            raise ProviderContractError(
                "dependency_unavailable",
                "a CosyVoice2 adapter dependency is unavailable; reinstall "
                "EvatarFramework-plugins",
            ) from exc
        raise ProviderContractError(
            "dependency_unavailable",
            "CosyVoice2 diagnostics require: pip install -e EvatarFramework-plugins",
        ) from exc
    except ImportError as exc:
        raise ProviderContractError(
            "dependency_unavailable",
            "CosyVoice2 adapters could not be imported; reinstall EvatarFramework-plugins",
        ) from exc
    from livekit.agents import APIConnectionError, APIStatusError, APITimeoutError

    try:
        result = await plugins.synthesize_cosyvoice2(
            text=text,
            base_url=provider.base_url,
            model=provider.model,
            mode=str(provider.settings.get("mode", "sft")),
            speaker_id=str(provider.settings.get("speaker_id", "")),
            prompt_text=str(provider.settings.get("prompt_text", "")),
            prompt_audio_url=str(provider.settings.get("prompt_audio_url", "")),
            instruct_text=str(provider.settings.get("instruct_text", "")),
            sample_rate=int(provider.settings.get("sample_rate", 22050)),
            api_key=credentials.get("api_key"),
            timeout=float(provider.settings.get("timeout_seconds", 15)),
            max_prompt_bytes=int(provider.settings.get("max_prompt_bytes", 10485760)),
            max_audio_bytes=max_audio_bytes,
        )
        if not isinstance(result, bytes):
            raise TypeError("CosyVoice2 diagnostic returned invalid audio")
        return result
    except ProviderContractError:
        raise
    except APITimeoutError as exc:
        raise ProviderRequestError(
            ProviderError("timeout", "CosyVoice2 request timed out", retryable=True)
        ) from exc
    except APIStatusError as exc:
        raise ProviderRequestError(
            ProviderError(
                "provider_error",
                f"CosyVoice2 returned HTTP {exc.status_code}",
                retryable=exc.retryable,
                status_code=exc.status_code,
            )
        ) from exc
    except APIConnectionError as exc:
        raise ProviderRequestError(
            ProviderError(
                "connection_failed", "CosyVoice2 connection failed", retryable=exc.retryable
            )
        ) from exc
    except Exception as exc:
        raise ProviderRequestError(
            ProviderError("malformed_response", "CosyVoice2 returned an invalid response")
        ) from exc


def _silent_wav() -> bytes:
    pcm = bytes(3200)
    return (
        b"RIFF"
        + struct.pack("<I", 36 + len(pcm))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
        + b"data"
        + struct.pack("<I", len(pcm))
        + pcm
    )
