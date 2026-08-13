"""Read-only hardware and runtime profile captured with each benchmark run."""

from __future__ import annotations

import importlib.metadata
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from ..providers.contracts import Capability
from ..providers.service import ProviderService


def _memory_gb() -> float | None:
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return None
    return round(psutil.virtual_memory().total / (1024**3), 1)


def _gpu_name() -> str | None:
    binary = shutil.which("nvidia-smi")
    if not binary:
        return None
    try:
        result = subprocess.run(
            [binary, "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    name = result.stdout.strip().splitlines()[0].strip() if result.stdout.strip() else None
    return name or None


def _framework_version() -> str:
    try:
        return importlib.metadata.version("evatar-framework")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def _provider_label(service: ProviderService | None, capability: Capability) -> str:
    if service is None:
        return "unconfigured"
    try:
        provider, _ = service.resolve_default(capability)
    except Exception:  # noqa: BLE001 - profiles are best effort
        return "unconfigured"
    return f"{provider.adapter_id}:{provider.model}"


@dataclass(frozen=True, slots=True)
class HardwareProfile:
    platform: str
    cpu: str
    cores: int
    memory_gb: float | None
    gpu: str | None
    python: str
    framework: str
    providers: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "cpu": self.cpu,
            "cores": self.cores,
            "memory_gb": self.memory_gb,
            "gpu": self.gpu,
            "python": self.python,
            "framework": self.framework,
            "providers": dict(self.providers),
        }


def collect_hardware(service: ProviderService | None = None) -> HardwareProfile:
    return HardwareProfile(
        platform=platform.platform(),
        cpu=platform.processor() or platform.machine(),
        cores=os.cpu_count() or 1,
        memory_gb=_memory_gb(),
        gpu=_gpu_name(),
        python=platform.python_version(),
        framework=_framework_version(),
        providers={
            "asr": _provider_label(service, Capability.ASR),
            "llm": _provider_label(service, Capability.LLM),
            "tts": _provider_label(service, Capability.TTS),
        },
    )
