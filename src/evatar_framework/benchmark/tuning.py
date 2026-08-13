"""Configurable latency tuning knobs and the first optimization loop guide."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from ..core.config import DEFAULT_TURN_HANDLING
from ..providers.contracts import Capability


@dataclass(frozen=True, slots=True)
class TuningProfile:
    endpointing_min_delay: float | None = None
    endpointing_max_delay: float | None = None
    endpointing_alpha: float | None = None
    interruption_min_duration: float | None = None
    tts_max_chunk_chars: int | None = None
    tts_num_threads: int | None = None
    asr_num_threads: int | None = None
    prewarm_tts: bool | None = None
    llm_keep_alive: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value is not None}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> TuningProfile:
        allowed = {field.name for field in fields(cls)}
        values: dict[str, Any] = {}
        for key, value in payload.items():
            if key not in allowed or value is None:
                continue
            if key == "llm_keep_alive":
                values[key] = float(value)
            elif key in {"tts_max_chunk_chars", "tts_num_threads", "asr_num_threads"}:
                values[key] = int(value)
            elif key == "prewarm_tts":
                values[key] = bool(value)
            else:
                values[key] = float(value)
        return cls(**values)


def load_tuning(path: Path) -> TuningProfile:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid tuning file {path}") from exc
    if not isinstance(payload, dict):
        raise TypeError(f"invalid tuning file {path}")
    return TuningProfile.from_dict(payload)


def settings_overrides(profile: TuningProfile) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for key in (
        "endpointing_min_delay",
        "endpointing_max_delay",
        "endpointing_alpha",
        "interruption_min_duration",
    ):
        value = getattr(profile, key)
        if value is not None:
            overrides[key] = value
    return overrides


def apply_adapter_tuning(
    capability: Capability,
    settings: Mapping[str, Any],
    profile: TuningProfile,
) -> dict[str, Any]:
    """Return a shallow copy of provider settings with benchmark overrides applied."""
    updated = dict(settings)
    if capability is Capability.ASR and profile.asr_num_threads is not None:
        updated["num_threads"] = profile.asr_num_threads
    if capability is Capability.TTS:
        if profile.tts_max_chunk_chars is not None:
            updated["max_chunk_chars"] = profile.tts_max_chunk_chars
        if profile.tts_num_threads is not None:
            updated["num_threads"] = profile.tts_num_threads
    return updated


def render_guide() -> str:
    defaults = DEFAULT_TURN_HANDLING
    return "\n".join(
        (
            "EvatarFramework latency tuning guide",
            "",
            "Apply one knob at a time, rerun both tracks, and keep changes only when",
            "`benchmark compare` passes with a lower p95.",
            "",
            "Endpointing (Agent Worker Settings / env):",
            f"  endpointing_min_delay        default {defaults.min_endpointing_delay}s",
            f"  endpointing_max_delay        default {defaults.max_endpointing_delay}s",
            f"  endpointing_alpha            default {defaults.endpointing_alpha}",
            f"  interruption_min_duration    default {defaults.min_interruption_duration}s",
            "",
            "Provider settings (per ASR/TTS provider record):",
            "  asr.num_threads              default 2",
            "  tts.num_threads              default 2",
            "  tts.max_chunk_chars          default 32 (lower = earlier first audio)",
            "",
            "Runtime/deployment knobs:",
            "  TTS prewarm at Worker start  already supported via adapter.start_prewarm()",
            "  LLM keep-alive               set Ollama keep_alive to -1 for hot models",
            "",
            "Stage track accepts `--tuning <file>`; session track tuning must be applied",
            "to the running Worker configuration before rerunning the benchmark.",
        )
    )
