from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .contracts import (
    MASKED_SECRET,
    Capability,
    FieldKind,
    ProviderContractError,
    ProviderInstance,
    ProviderWrite,
    validate_endpoint,
)
from .registry import iter_adapters, validate_adapter
from .secrets import SecretStore, merge_hidden_credentials
from .store import ProviderStore


class ProviderService:
    def __init__(self, store: ProviderStore, secrets: SecretStore) -> None:
        self.store = store
        self.secrets = secrets

    def create(self, write: ProviderWrite) -> ProviderInstance:
        provider_id = str(uuid.uuid4())
        validated = self._validate(write)
        now = datetime.now(UTC)
        value = ProviderInstance(
            id=provider_id,
            capability=validated.capability,
            adapter_id=validated.adapter_id,
            display_name=validated.display_name,
            base_url=validated.base_url,
            model=validated.model,
            settings=validated.settings,
            secret_envelope=self.secrets.encrypt(provider_id, validated.credentials),
            enabled=validated.enabled,
            is_default=validated.is_default and validated.enabled,
            created_at=now,
            updated_at=now,
        )
        self.store.save(value)
        return value

    def update(self, provider_id: str, write: ProviderWrite) -> ProviderInstance:
        current = self.require(provider_id)
        validated = self._validate(write)
        if validated.capability is not current.capability:
            raise ProviderContractError(
                "immutable_capability", "provider capability cannot be changed"
            )
        credentials = merge_hidden_credentials(
            self.secrets.decrypt(provider_id, current.secret_envelope), validated.credentials
        )
        value = replace(
            current,
            adapter_id=validated.adapter_id,
            display_name=validated.display_name,
            base_url=validated.base_url,
            model=validated.model,
            settings=validated.settings,
            secret_envelope=self.secrets.encrypt(provider_id, credentials),
            enabled=validated.enabled,
            is_default=validated.is_default and validated.enabled,
            updated_at=datetime.now(UTC),
        )
        self.store.save(value)
        return value

    def set_default(self, provider_id: str) -> ProviderInstance:
        current = self.require(provider_id)
        if not current.enabled:
            raise ProviderContractError(
                "provider_disabled", "a disabled provider cannot be the default"
            )
        value = replace(current, is_default=True, updated_at=datetime.now(UTC))
        self.store.save(value)
        return value

    def require(self, provider_id: str) -> ProviderInstance:
        value = self.store.get(provider_id)
        if value is None:
            raise ProviderContractError("provider_not_found", "provider not found")
        return value

    def resolve_default(self, capability: Capability) -> tuple[ProviderInstance, dict[str, str]]:
        value = self.store.get_default(capability)
        if value is None:
            raise ProviderContractError(
                "default_not_configured",
                f"no enabled default {capability.value} provider is configured",
            )
        validate_adapter(value.adapter_id, capability)
        return value, self.secrets.decrypt(value.id, value.secret_envelope)

    def public(self, value: ProviderInstance) -> dict[str, Any]:
        adapter = validate_adapter(value.adapter_id, value.capability)
        secret_fields = {field.name for field in adapter.fields if field.kind is FieldKind.SECRET}
        return {
            "id": value.id,
            "capability": value.capability.value,
            "adapter": value.adapter_id,
            "name": value.display_name,
            "base_url": value.base_url,
            "model": value.model,
            "settings": value.settings,
            "secrets": {
                name: {
                    "configured": value.secret_envelope is not None,
                    "masked": MASKED_SECRET if value.secret_envelope is not None else "",
                }
                for name in sorted(secret_fields)
            },
            "enabled": value.enabled,
            "is_default": value.is_default,
            "created_at": value.created_at.isoformat(),
            "updated_at": value.updated_at.isoformat(),
        }

    @staticmethod
    def schema() -> dict[str, Any]:
        return {
            "adapters": [
                {
                    "id": adapter.id,
                    "capability": adapter.capability.value,
                    "label": adapter.label,
                    "supports_test": adapter.supports_test,
                    "supports_streaming": adapter.supports_streaming,
                    "fields": [
                        {
                            "name": field.name,
                            "kind": field.kind.value,
                            "label": field.label,
                            "required": field.required,
                            "default": field.default,
                            "options": list(field.options),
                        }
                        for field in adapter.fields
                    ],
                }
                for adapter in iter_adapters()
            ]
        }

    @staticmethod
    def _validate(write: ProviderWrite) -> ProviderWrite:
        adapter = validate_adapter(write.adapter_id, write.capability)
        name = write.display_name.strip()
        model = write.model.strip()
        if not name or len(name) > 128:
            raise ProviderContractError(
                "invalid_name", "provider name must contain 1 to 128 characters"
            )
        if not model or len(model) > 256:
            raise ProviderContractError(
                "invalid_model", "provider model must contain 1 to 256 characters"
            )
        local_urls = {
            "piper": "local://piper",
            "sherpa-melo-tts": "local://sherpa-melo-tts",
            "sherpa-onnx-streaming": "local://sherpa-onnx",
        }
        base_url = (
            _validate_local_url(write.base_url, expected=local_urls[adapter.id])
            if adapter.id in local_urls
            else validate_endpoint(write.base_url)
        )
        settings = dict(write.settings)
        allowed = {
            field.name: field for field in adapter.fields if field.kind is not FieldKind.SECRET
        }
        unknown = settings.keys() - allowed.keys()
        if unknown:
            raise ProviderContractError(
                "invalid_settings", f"unknown settings: {', '.join(sorted(unknown))}"
            )
        for field in allowed.values():
            if field.required and not settings.get(field.name) and field.default is None:
                raise ProviderContractError("invalid_settings", f"{field.name} is required")
            if field.name not in settings and field.default is not None:
                settings[field.name] = field.default
            if (
                field.kind is FieldKind.SELECT
                and field.name in settings
                and settings[field.name] not in field.options
            ):
                raise ProviderContractError("invalid_settings", f"invalid {field.name} option")
            if field.kind is FieldKind.NUMBER and field.name in settings:
                value = settings[field.name]
                allow_zero = adapter.id == "sherpa-melo-tts" and field.name == "sid"
                invalid_number = (
                    value < 0 if allow_zero else value <= 0
                ) if isinstance(value, (int, float)) else True
                if isinstance(value, bool) or not isinstance(value, (int, float)) or invalid_number:
                    raise ProviderContractError(
                        "invalid_settings",
                        f"{field.name} must be a non-negative number"
                        if allow_zero
                        else f"{field.name} must be a positive number",
                    )
        secret_fields = {field.name for field in adapter.fields if field.kind is FieldKind.SECRET}
        unknown_secrets = write.credentials.keys() - secret_fields
        if unknown_secrets:
            raise ProviderContractError("invalid_credentials", "unknown credential fields")
        if adapter.supports_streaming:
            websocket_url = settings.get("websocket_url")
            if websocket_url:
                settings["websocket_url"] = validate_endpoint(str(websocket_url), websocket=True)
        ProviderService._validate_adapter_settings(adapter.id, settings)
        return replace(write, display_name=name, base_url=base_url, model=model, settings=settings)

    @staticmethod
    def _validate_adapter_settings(adapter_id: str, settings: dict[str, Any]) -> None:
        if adapter_id == "sherpa-onnx-streaming":
            for name in ("tokens_path", "encoder_path", "decoder_path", "joiner_path"):
                value = settings.get(name)
                if not isinstance(value, str) or not value.strip():
                    raise ProviderContractError("invalid_settings", f"{name} is required")
                settings[name] = str(Path(value).expanduser())
            return
        if adapter_id == "sherpa-melo-tts":
            for name in (
                "model_path",
                "lexicon_path",
                "tokens_path",
                "date_fst",
                "number_fst",
                "phone_fst",
            ):
                value = settings.get(name)
                if not isinstance(value, str) or not value.strip():
                    raise ProviderContractError("invalid_settings", f"{name} is required")
                settings[name] = str(Path(value).expanduser())
            sid = settings.get("sid", 0)
            if isinstance(sid, bool):
                raise ProviderContractError("invalid_settings", "sid must be a non-negative integer")
            try:
                parsed_sid = int(str(sid))
            except ValueError as exc:
                raise ProviderContractError(
                    "invalid_settings", "sid must be a non-negative integer"
                ) from exc
            if parsed_sid < 0:
                raise ProviderContractError(
                    "invalid_settings", "sid must be a non-negative integer"
                )
            settings["sid"] = parsed_sid
            return
        if adapter_id != "piper":
            return
        model_path = settings.get("model_path")
        if not isinstance(model_path, str) or not model_path.strip():
            raise ProviderContractError("invalid_settings", "model_path is required")
        settings["model_path"] = str(Path(model_path).expanduser())
        config_path = settings.get("config_path")
        if config_path:
            settings["config_path"] = str(Path(str(config_path)).expanduser())
        speaker_id = settings.get("speaker_id")
        if speaker_id not in {None, ""}:
            try:
                parsed_speaker_id = int(str(speaker_id))
            except ValueError as exc:
                raise ProviderContractError(
                    "invalid_settings", "speaker_id must be a non-negative integer"
                ) from exc
            if parsed_speaker_id < 0:
                raise ProviderContractError(
                    "invalid_settings", "speaker_id must be a non-negative integer"
                )
            settings["speaker_id"] = str(parsed_speaker_id)


def _validate_local_url(value: str, *, expected: str) -> str:
    if value.strip().rstrip("/") != expected:
        raise ProviderContractError(
            "invalid_endpoint", f"local provider base URL must be {expected}"
        )
    return expected
