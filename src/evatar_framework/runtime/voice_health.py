"""Bounded, read-only readiness probes for the browser voice console."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..core.config import Settings
from ..providers.contracts import Capability
from ..providers.service import ProviderService

HealthStatus = str
Probe = Callable[[], Awaitable[tuple[HealthStatus, str | None]]]


def _checked() -> str:
    return datetime.now(UTC).isoformat()


async def _probe_livekit(config: Settings) -> tuple[HealthStatus, str | None]:
    if not config.livekit_url:
        return "unavailable", "livekit_not_configured"
    # A websocket URL is configuration evidence only; service reachability is
    # intentionally bounded and never starts or manages LiveKit.
    try:
        import httpx

        url = config.livekit_url.replace("ws://", "http://", 1).replace("wss://", "https://", 1)
        async with httpx.AsyncClient(timeout=1.0) as client:
            response = await client.get(url)
        return ("ready", None) if response.status_code < 500 else ("degraded", "livekit_http_error")
    except Exception:  # noqa: BLE001 - health probes must never fail the endpoint
        return "degraded", "livekit_unreachable"


async def _probe_worker(config: Settings) -> tuple[HealthStatus, str | None]:
    heartbeat = config.data_dir / "agent-heartbeat.json"
    try:
        payload = json.loads(heartbeat.read_text(encoding="utf-8"))
        updated_at = float(payload["updated_at"])
        pid = int(payload["pid"])
        age = max(0.0, time.time() - updated_at)
        if age > 10 or pid <= 0:
            return "unavailable", "worker_heartbeat_stale"
        # Windows doesn't implement POSIX's signal-0 process probe. A fresh
        # heartbeat is the authoritative liveness signal there.
        if os.name != "nt":
            try:
                os.kill(pid, 0)
            except OSError:
                return "unavailable", "worker_process_missing"
        return ("ready", None) if age <= 4 else ("degraded", "worker_heartbeat_delayed")
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return "unavailable", "worker_not_started"


async def _probe_provider(
    service: ProviderService, capability: Capability
) -> tuple[HealthStatus, str | None]:
    try:
        provider, _ = service.resolve_default(capability)
        if provider.adapter_id == "sherpa-onnx-streaming":
            plugin_status = _probe_local_plugin()
            if plugin_status is not None:
                return plugin_status
            try:
                sherpa_available = importlib.util.find_spec("sherpa_onnx") is not None
            except (ImportError, ModuleNotFoundError):
                sherpa_available = False
            if not sherpa_available:
                return "unavailable", "sherpa_dependency_missing"
            paths = (
                Path(str(provider.settings.get(name, ""))).expanduser()
                for name in ("tokens_path", "encoder_path", "decoder_path", "joiner_path")
            )
            if not all(path.is_file() for path in paths):
                return "unavailable", "sherpa_model_missing"
            return "ready", None
        if provider.adapter_id == "piper":
            plugin_status = _probe_local_plugin()
            if plugin_status is not None:
                return plugin_status
            try:
                piper_available = importlib.util.find_spec("piper.voice") is not None
            except (ImportError, ModuleNotFoundError):
                piper_available = False
            if not piper_available:
                return "unavailable", "piper_dependency_missing"
            model_path = Path(str(provider.settings.get("model_path", ""))).expanduser()
            configured = provider.settings.get("config_path")
            config_path = (
                Path(str(configured)).expanduser()
                if configured
                else Path(f"{model_path}.json")
            )
            if not model_path.is_file() or not config_path.is_file():
                return "unavailable", "piper_model_missing"
            return "ready", None
        if provider.adapter_id == "sherpa-melo-tts":
            plugin_status = _probe_local_plugin()
            if plugin_status is not None:
                return plugin_status
            try:
                melo_available = importlib.util.find_spec("sherpa_onnx") is not None
            except (ImportError, ModuleNotFoundError):
                melo_available = False
            if not melo_available:
                return "unavailable", "sherpa_dependency_missing"
            paths = (
                Path(str(provider.settings.get(name, ""))).expanduser()
                for name in (
                    "model_path",
                    "lexicon_path",
                    "tokens_path",
                    "date_fst",
                    "number_fst",
                    "phone_fst",
                )
            )
            if not all(path.is_file() for path in paths):
                return "unavailable", "melo_model_missing"
            return "ready", None
        endpoint = provider.base_url
        if capability is Capability.ASR:
            endpoint = str(provider.settings.get("websocket_url", endpoint))
        parsed = urlsplit(endpoint)
        if parsed.scheme not in {"http", "https", "ws", "wss"} or not parsed.hostname:
            return "unavailable", "invalid_provider_endpoint"
        port = parsed.port or (443 if parsed.scheme in {"https", "wss"} else 80)
        _reader, writer = await asyncio.open_connection(
            parsed.hostname,
            port,
            ssl=parsed.scheme in {"https", "wss"},
        )
        writer.close()
        await writer.wait_closed()
        return "ready", None
    except (OSError, ValueError):
        return "unavailable", "provider_unreachable"
    except Exception as exc:  # noqa: BLE001 - provider diagnostics are best effort
        code = getattr(exc, "code", "provider_not_configured")
        return "unavailable", str(code)


def _probe_local_plugin() -> tuple[HealthStatus, str | None] | None:
    """Report the optional adapter package before checking its native runtime.

    ``find_spec`` keeps this probe side-effect free: importing the package can
    load LiveKit classes and model bindings, neither of which belongs in an
    HTTP health request.  A present package with a missing transitive runtime
    is reported separately so the UI does not suggest reinstalling the wrong
    package.
    """
    try:
        if importlib.util.find_spec("evatar_framework_plugins") is None:
            return "unavailable", "dependency_unavailable"
    except (ImportError, ModuleNotFoundError, ValueError):
        return "unavailable", "dependency_unavailable"
    return None


async def _run_probe(probe: Probe, timeout: float = 1.5) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        status, error_code = await asyncio.wait_for(probe(), timeout)
    except TimeoutError:
        status, error_code = "degraded", "probe_timeout"
    except Exception:  # noqa: BLE001 - isolate every independently supplied probe
        status, error_code = "degraded", "probe_failed"
    return {
        "status": status,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        "checked_at": _checked(),
        **({"error_code": error_code} if error_code else {}),
    }


async def collect_voice_health(config: Settings, service: ProviderService) -> dict[str, Any]:
    probes: dict[str, Probe] = {
        "livekit": lambda: _probe_livekit(config),
        "agent_worker": lambda: _probe_worker(config),
        "asr": lambda: _probe_provider(service, Capability.ASR),
        "llm": lambda: _probe_provider(service, Capability.LLM),
        "tts": lambda: _probe_provider(service, Capability.TTS),
    }
    names = tuple(probes)
    results = await asyncio.gather(*(_run_probe(probes[name]) for name in names))
    components = dict(zip(names, results, strict=True))
    statuses = {component["status"] for component in components.values()}
    # A degraded probe is still an observed service state.  Report it as
    # degraded even when every component is degraded; treating that case as
    # unavailable loses the distinction the endpoint is meant to expose.
    aggregate = (
        "ready"
        if statuses == {"ready"}
        else "degraded"
        if statuses & {"ready", "degraded"}
        else "unavailable"
    )
    return {"status": aggregate, "components": components, "checked_at": _checked()}
