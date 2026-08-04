from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from evatar_framework.core.config import Settings
from evatar_framework.providers.contracts import Capability, ProviderWrite
from evatar_framework.providers.secrets import AESGCMSecretStore
from evatar_framework.providers.service import ProviderService
from evatar_framework.providers.store import ProviderStore
from evatar_framework.runtime import voice_health


def test_all_degraded_components_remain_degraded_aggregate(
    tmp_path: Path, monkeypatch: Any
) -> None:
    service = ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"), AESGCMSecretStore(bytes(32))
    )

    async def degraded(_probe: Any, timeout: float = 1.5) -> dict[str, Any]:
        return {
            "status": "degraded",
            "latency_ms": 1.0,
            "checked_at": "2026-07-31T00:00:00+00:00",
        }

    monkeypatch.setattr(voice_health, "_run_probe", degraded)
    result = asyncio.run(voice_health.collect_voice_health(Settings(data_dir=tmp_path), service))

    assert result["status"] == "degraded"
    assert {item["status"] for item in result["components"].values()} == {"degraded"}


def test_local_provider_is_not_ready_without_external_adapter_package(
    tmp_path: Path, monkeypatch: Any
) -> None:
    service = ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"), AESGCMSecretStore(bytes(32))
    )
    paths = {}
    for name in ("tokens_path", "encoder_path", "decoder_path", "joiner_path"):
        path = tmp_path / name
        path.write_bytes(b"model")
        paths[name] = str(path)
    service.create(
        ProviderWrite(
            capability=Capability.ASR,
            adapter_id="sherpa-onnx-streaming",
            display_name="Local ASR",
            base_url="local://sherpa-onnx",
            model="streaming-zipformer-zh",
            settings=paths,
            credentials={},
            enabled=True,
            is_default=True,
        )
    )

    original_find_spec = voice_health.importlib.util.find_spec

    def find_spec(name: str) -> object | None:
        if name == "evatar_framework_plugins":
            return None
        return original_find_spec(name)

    monkeypatch.setattr(voice_health.importlib.util, "find_spec", find_spec)
    result = asyncio.run(voice_health._probe_provider(service, Capability.ASR))

    assert result == ("unavailable", "dependency_unavailable")
