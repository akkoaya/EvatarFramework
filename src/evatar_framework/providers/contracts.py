from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum
from typing import Any
from urllib.parse import urlparse

HIDDEN_SECRET = "[__HIDDEN__]"
MASKED_SECRET = "********"


class Capability(str, Enum):
    ASR = "asr"
    LLM = "llm"
    TTS = "tts"


class FieldKind(str, Enum):
    TEXT = "text"
    URL = "url"
    NUMBER = "number"
    SELECT = "select"
    SECRET = "secret"


@dataclass(frozen=True)
class FieldSchema:
    name: str
    kind: FieldKind
    label: str
    required: bool = False
    default: str | int | float | None = None
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class AdapterDefinition:
    id: str
    capability: Capability
    label: str
    fields: tuple[FieldSchema, ...]
    supports_test: bool = True
    supports_streaming: bool = False


@dataclass(frozen=True)
class ProviderInstance:
    id: str
    capability: Capability
    adapter_id: str
    display_name: str
    base_url: str
    model: str
    settings: dict[str, Any] = field(default_factory=dict)
    secret_envelope: str | None = None
    enabled: bool = True
    is_default: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class ProviderWrite:
    capability: Capability
    adapter_id: str
    display_name: str
    base_url: str
    model: str
    settings: dict[str, Any] = field(default_factory=dict)
    credentials: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    is_default: bool = False


@dataclass(frozen=True)
class ProviderError:
    code: str
    message: str
    retryable: bool = False
    status_code: int | None = None


class ProviderContractError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def validate_endpoint(url: str, *, websocket: bool = False) -> str:
    value = url.strip().rstrip("/")
    parsed = urlparse(value)
    allowed = {"ws", "wss"} if websocket else {"http", "https"}
    if parsed.scheme not in allowed or not parsed.netloc or parsed.username or parsed.password:
        schemes = "ws/wss" if websocket else "http/https"
        raise ProviderContractError(
            "invalid_endpoint", f"endpoint must be an absolute {schemes} URL"
        )
    return value
