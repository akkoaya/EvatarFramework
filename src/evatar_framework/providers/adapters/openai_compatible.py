from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from ..contracts import ProviderError, ProviderInstance


@dataclass(frozen=True)
class ASRResult:
    transcript: str
    total_ms: float


@dataclass(frozen=True)
class TTSResult:
    audio: bytes
    content_type: str
    total_ms: float


class ProviderRequestError(RuntimeError):
    def __init__(self, error: ProviderError) -> None:
        super().__init__(error.message)
        self.error = error


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        timeout_seconds: float = 15,
        max_response_bytes: int = 10 * 1024 * 1024,
        transport: Any = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self._transport = transport

    async def transcribe(
        self,
        provider: ProviderInstance,
        credentials: dict[str, str],
        audio: bytes,
        *,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
    ) -> ASRResult:
        started = time.perf_counter()
        response = await self._request(
            "POST",
            self._url(provider, "/audio/transcriptions"),
            credentials,
            data={"model": provider.model, **self._language(provider)},
            files={"file": (filename, audio, content_type)},
        )
        payload = self._json(response)
        transcript = payload.get("text")
        if not isinstance(transcript, str):
            raise ProviderRequestError(
                ProviderError("malformed_response", "transcription response is missing text")
            )
        return ASRResult(transcript, (time.perf_counter() - started) * 1000)

    async def chat(
        self,
        provider: ProviderInstance,
        credentials: dict[str, str],
        messages: list[dict[str, str]],
        *,
        stream: bool = False,
    ) -> dict[str, Any] | AsyncIterator[str]:
        body: dict[str, Any] = {"model": provider.model, "messages": messages, "stream": stream}
        for key in ("temperature", "reasoning_effort"):
            if key in provider.settings and provider.settings[key] not in (None, "none"):
                body[key] = provider.settings[key]
        if stream:
            return self._stream_chat(provider, credentials, body)
        response = await self._request(
            "POST", self._url(provider, "/chat/completions"), credentials, json=body
        )
        payload = self._json(response)
        try:
            text = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderRequestError(
                ProviderError("malformed_response", "chat response is missing message content")
            ) from exc
        if not isinstance(text, str):
            raise ProviderRequestError(
                ProviderError("malformed_response", "chat response content is invalid")
            )
        return {"text": text}

    async def synthesize(
        self, provider: ProviderInstance, credentials: dict[str, str], text: str
    ) -> TTSResult:
        started = time.perf_counter()
        body = {
            "model": provider.model,
            "input": text,
            "voice": provider.settings.get("voice", "alloy"),
            "response_format": provider.settings.get("response_format", "mp3"),
        }
        response = await self._request(
            "POST", self._url(provider, "/audio/speech"), credentials, json=body
        )
        return TTSResult(
            response.content,
            response.headers.get("content-type", "application/octet-stream"),
            (time.perf_counter() - started) * 1000,
        )

    async def _stream_chat(
        self, provider: ProviderInstance, credentials: dict[str, str], body: dict[str, Any]
    ) -> AsyncIterator[str]:
        httpx = self._httpx()
        size = 0
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client,
                client.stream(
                    "POST",
                    self._url(provider, "/chat/completions"),
                    headers=self._headers(credentials),
                    json=body,
                ) as response,
            ):
                self._raise_status(response)
                async for line in response.aiter_lines():
                    size += len(line.encode())
                    if size > self.max_response_bytes:
                        raise ProviderRequestError(
                            ProviderError(
                                "response_too_large", "provider response exceeded the size limit"
                            )
                        )
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        payload = json.loads(data)
                        token = payload["choices"][0]["delta"].get("content", "")
                    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
                        raise ProviderRequestError(
                            ProviderError(
                                "malformed_response", "chat stream contained an invalid event"
                            )
                        ) from exc
                    if not isinstance(token, str):
                        raise ProviderRequestError(
                            ProviderError("malformed_response", "chat stream token is invalid")
                        )
                    if token:
                        yield token
        except ProviderRequestError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderRequestError(
                ProviderError("timeout", "provider request timed out", retryable=True)
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderRequestError(
                ProviderError("connection_failed", "provider connection failed", retryable=True)
            ) from exc

    async def _request(
        self, method: str, url: str, credentials: dict[str, str], **kwargs: Any
    ) -> Any:
        httpx = self._httpx()
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client,
                client.stream(
                    method, url, headers=self._headers(credentials), **kwargs
                ) as response,
            ):
                self._raise_status(response)
                chunks: list[bytes] = []
                size = 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > self.max_response_bytes:
                        raise ProviderRequestError(
                            ProviderError(
                                "response_too_large", "provider response exceeded the size limit"
                            )
                        )
                    chunks.append(chunk)
                response._content = b"".join(chunks)
                return response
        except ProviderRequestError:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderRequestError(
                ProviderError("timeout", "provider request timed out", retryable=True)
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderRequestError(
                ProviderError("connection_failed", "provider connection failed", retryable=True)
            ) from exc

    @staticmethod
    def _url(provider: ProviderInstance, path: str) -> str:
        base = provider.base_url.rstrip("/")
        return base + path if base.endswith("/v1") else base + "/v1" + path

    @staticmethod
    def _headers(credentials: dict[str, str]) -> dict[str, str]:
        key = credentials.get("api_key")
        return {"Authorization": f"Bearer {key}"} if key else {}

    @staticmethod
    def _language(provider: ProviderInstance) -> dict[str, str]:
        value = provider.settings.get("language")
        return {"language": str(value)} if value else {}

    @staticmethod
    def _json(response: Any) -> dict[str, Any]:
        try:
            value = response.json()
        except (ValueError, UnicodeError) as exc:
            raise ProviderRequestError(
                ProviderError("malformed_response", "provider returned invalid JSON")
            ) from exc
        if not isinstance(value, dict):
            raise ProviderRequestError(
                ProviderError("malformed_response", "provider returned an invalid object")
            )
        return value

    @staticmethod
    def _raise_status(response: Any) -> None:
        if response.is_redirect:
            raise ProviderRequestError(
                ProviderError(
                    "redirect_rejected",
                    "provider redirects are not allowed",
                    status_code=response.status_code,
                )
            )
        if response.is_error:
            raise ProviderRequestError(
                ProviderError(
                    "provider_error",
                    f"provider returned HTTP {response.status_code}",
                    retryable=response.status_code >= 500,
                    status_code=response.status_code,
                )
            )

    @staticmethod
    def _httpx() -> Any:
        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("httpx is required for remote providers") from exc
        return httpx
