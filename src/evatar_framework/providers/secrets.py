from __future__ import annotations

import base64
import json
import os
import time
from collections import OrderedDict
from pathlib import Path
from typing import Protocol

from .contracts import HIDDEN_SECRET, ProviderContractError


class SecretStore(Protocol):
    def encrypt(self, provider_id: str, values: dict[str, str]) -> str | None: ...
    def decrypt(self, provider_id: str, envelope: str | None) -> dict[str, str]: ...


def load_master_key(path: Path, environment_value: str | None = None) -> bytes:
    raw = (
        environment_value
        if environment_value is not None
        else os.getenv("EVATAR_FRAMEWORK_SECRET_KEY")
    )
    if raw:
        try:
            key = base64.urlsafe_b64decode(raw.encode())
        except Exception as exc:
            raise ProviderContractError(
                "invalid_secret_key", "secret key must be URL-safe base64"
            ) from exc
        if len(key) != 32:
            raise ProviderContractError("invalid_secret_key", "secret key must decode to 32 bytes")
        return key
    if path.exists():
        return _read_key(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = os.urandom(32)
    encoded = base64.urlsafe_b64encode(key)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        descriptor = os.open(path, flags, 0o600)
    except FileExistsError:
        # Web and Agent may initialize the shared volume at the same time. The
        # exclusive creator wins; the other process must use exactly that key.
        return _read_key(path)
    try:
        os.write(descriptor, encoded)
    finally:
        os.close(descriptor)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def _read_key(path: Path) -> bytes:
    try:
        key = base64.urlsafe_b64decode(path.read_bytes())
    except Exception as exc:
        raise ProviderContractError(
            "invalid_secret_key", "stored secret key is unreadable"
        ) from exc
    if len(key) != 32:
        raise ProviderContractError("invalid_secret_key", "stored secret key is invalid")
    return key


class AESGCMSecretStore:
    def __init__(self, key: bytes, *, ttl_seconds: float = 60, max_entries: int = 128) -> None:
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:
            raise RuntimeError("cryptography is required for provider credentials") from exc
        if len(key) != 32:
            raise ValueError("AES-GCM key must be 32 bytes")
        self._cipher = AESGCM(key)
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._cache: OrderedDict[tuple[str, str], tuple[float, dict[str, str]]] = OrderedDict()

    def encrypt(self, provider_id: str, values: dict[str, str]) -> str | None:
        clean = {key: value for key, value in values.items() if value and value != HIDDEN_SECRET}
        if not clean:
            return None
        nonce = os.urandom(12)
        plaintext = json.dumps(clean, sort_keys=True, separators=(",", ":")).encode()
        ciphertext = self._cipher.encrypt(nonce, plaintext, self._aad(provider_id))
        return json.dumps(
            {"v": 1, "nonce": self._encode(nonce), "ciphertext": self._encode(ciphertext)},
            separators=(",", ":"),
        )

    def decrypt(self, provider_id: str, envelope: str | None) -> dict[str, str]:
        if envelope is None:
            return {}
        cache_key = (provider_id, envelope)
        cached = self._cache.get(cache_key)
        now = time.monotonic()
        if cached is not None and cached[0] > now:
            self._cache.move_to_end(cache_key)
            return dict(cached[1])
        try:
            value = json.loads(envelope)
            if value.get("v") != 1:
                raise ValueError
            plaintext = self._cipher.decrypt(
                self._decode(value["nonce"]),
                self._decode(value["ciphertext"]),
                self._aad(provider_id),
            )
            decoded = json.loads(plaintext)
            if not isinstance(decoded, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in decoded.items()
            ):
                raise ValueError
        except Exception as exc:
            raise ProviderContractError(
                "credential_decryption_failed", "provider credentials could not be decrypted"
            ) from exc
        self._cache[cache_key] = (now + self._ttl, decoded)
        self._cache.move_to_end(cache_key)
        while len(self._cache) > self._max_entries:
            self._cache.popitem(last=False)
        return dict(decoded)

    @staticmethod
    def _aad(provider_id: str) -> bytes:
        return f"evatar-provider:v1:{provider_id}".encode()

    @staticmethod
    def _encode(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).decode()

    @staticmethod
    def _decode(value: str) -> bytes:
        return base64.urlsafe_b64decode(value.encode())


def merge_hidden_credentials(current: dict[str, str], submitted: dict[str, str]) -> dict[str, str]:
    result = dict(current)
    for key, value in submitted.items():
        if value == HIDDEN_SECRET:
            continue
        if value:
            result[key] = value
        else:
            result.pop(key, None)
    return result
