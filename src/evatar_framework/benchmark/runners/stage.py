"""Stage-level benchmark runner using the production LiveKit adapters."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from ...core.config import Settings
from ...providers.contracts import Capability
from ...providers.service import ProviderService
from ...tooling.acoustic import read_pcm16_mono
from ..fixtures import ASR_SAMPLE_RATE, FixtureManifest, transcript_matches
from ..hardware import collect_hardware
from ..report import (
    RunDocument,
    SampleRecord,
    new_run_id,
    summarize_samples,
    write_run,
)
from ..tuning import TuningProfile, apply_adapter_tuning

StageCapability = Literal["asr", "llm", "tts"]
AdapterFactory = Callable[[ProviderService, Capability, TuningProfile], Any]


class PushableStream(Protocol):
    def push_frame(self, frame: Any) -> None: ...

    def end_input(self) -> None: ...

    def __aiter__(self) -> Any: ...

    async def aclose(self) -> None: ...


def default_adapter_factory(
    service: ProviderService, capability: Capability, tuning: TuningProfile
) -> Any:
    from ...integrations.livekit.providers import (
        resolve_livekit_llm,
        resolve_livekit_stt,
        resolve_livekit_tts,
    )

    overrides = apply_adapter_tuning(capability, {}, tuning)
    if capability is Capability.ASR:
        return resolve_livekit_stt(service, settings_override=overrides)
    if capability is Capability.LLM:
        return resolve_livekit_llm(service)
    return resolve_livekit_tts(service, settings_override=overrides)


def _speech_text(event: Any) -> str:
    alternatives = getattr(event, "alternatives", None)
    if isinstance(alternatives, list) and alternatives:
        value = getattr(alternatives[0], "text", None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    value = getattr(event, "text", None)
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(event, str):
        return event.strip()
    return ""


def _is_final(event: Any) -> bool:
    event_type = getattr(event, "type", None)
    value = str(getattr(event_type, "value", event_type)).lower()
    return "final" in value


def _chunk_text(chunk: Any) -> str:
    if isinstance(chunk, str):
        return chunk
    delta = getattr(chunk, "delta", None)
    if isinstance(delta, str):
        return delta
    content = getattr(delta, "content", None)
    if isinstance(content, str):
        return content
    text = getattr(chunk, "text", None)
    return text if isinstance(text, str) else ""


def _audio_bytes(audio: Any) -> int:
    frame = getattr(audio, "frame", None)
    data = getattr(frame, "data", None)
    if not isinstance(data, (bytes, memoryview)):
        data = getattr(audio, "data", None)
    return len(data) if isinstance(data, (bytes, memoryview)) else 0


async def _asr_sample(
    adapter: Any,
    wav_path: Path,
    expected: str,
    repeat: int,
) -> SampleRecord:
    rate, samples = read_pcm16_mono(wav_path)
    if rate != ASR_SAMPLE_RATE:
        return SampleRecord(
            stage="asr",
            fixture=wav_path.name,
            repeat=repeat,
            ok=False,
            error=f"fixture must be {ASR_SAMPLE_RATE} Hz mono PCM16",
        )
    stream: PushableStream = adapter.stream()
    started = time.perf_counter()
    first_ms: float | None = None
    final_text = ""
    frame_samples = int(ASR_SAMPLE_RATE * 0.08)
    pcm = samples.tobytes()

    async def feed() -> None:
        from livekit import rtc

        for offset in range(0, len(pcm), frame_samples * 2):
            chunk = pcm[offset : offset + frame_samples * 2]
            if not chunk:
                continue
            frame = rtc.AudioFrame(
                data=chunk,
                sample_rate=ASR_SAMPLE_RATE,
                num_channels=1,
                samples_per_channel=len(chunk) // 2,
            )
            stream.push_frame(frame)
        stream.end_input()

    feed_task = asyncio.create_task(feed())
    try:
        async for event in stream:
            text = _speech_text(event)
            if first_ms is None and text:
                first_ms = (time.perf_counter() - started) * 1000
            if _is_final(event) and text:
                final_text = text
    finally:
        await asyncio.gather(feed_task, return_exceptions=True)
        await stream.aclose()
    duration_ms = (time.perf_counter() - started) * 1000
    ok = bool(final_text.strip())
    return SampleRecord(
        stage="asr",
        fixture=wav_path.name,
        repeat=repeat,
        first_response_ms=round(first_ms, 2) if first_ms is not None else None,
        duration_ms=round(duration_ms, 2),
        ok=ok,
        error=None if ok else "no transcript produced",
        extra={
            "transcript": final_text,
            "expected": expected,
            "expected_match": transcript_matches(final_text, expected) if final_text else False,
        },
    )


async def _llm_sample(adapter: Any, prompt: str, repeat: int) -> SampleRecord:
    from livekit.agents.llm import ChatContext, ChatMessage

    chat_ctx = ChatContext(items=[ChatMessage(role="user", content=[prompt])])
    stream = adapter.chat(chat_ctx=chat_ctx)
    started = time.perf_counter()
    first_ms: float | None = None
    full_text = ""
    try:
        async for chunk in stream:
            text = _chunk_text(chunk)
            if first_ms is None and text:
                first_ms = (time.perf_counter() - started) * 1000
            full_text += text
    finally:
        close = getattr(stream, "aclose", None)
        if callable(close):
            await close()
    duration_ms = (time.perf_counter() - started) * 1000
    ok = bool(full_text.strip())
    return SampleRecord(
        stage="llm",
        fixture="prompt",
        repeat=repeat,
        first_response_ms=round(first_ms, 2) if first_ms is not None else None,
        duration_ms=round(duration_ms, 2),
        ok=ok,
        error=None if ok else "empty LLM response",
        extra={"text": full_text.strip()},
    )


async def _tts_sample(adapter: Any, sentence: str, repeat: int) -> SampleRecord:
    stream = adapter.synthesize(sentence)
    started = time.perf_counter()
    first_ms: float | None = None
    audio_bytes = 0
    try:
        async for audio in stream:
            if first_ms is None:
                first_ms = (time.perf_counter() - started) * 1000
            audio_bytes += _audio_bytes(audio)
    finally:
        close = getattr(stream, "aclose", None)
        if callable(close):
            await close()
    duration_ms = (time.perf_counter() - started) * 1000
    ok = audio_bytes > 0
    return SampleRecord(
        stage="tts",
        fixture=sentence[:24],
        repeat=repeat,
        first_response_ms=round(first_ms, 2) if first_ms is not None else None,
        duration_ms=round(duration_ms, 2),
        ok=ok,
        error=None if ok else "TTS returned no audio",
        extra={"audio_bytes": audio_bytes},
    )


async def run_stage_benchmark(
    settings: Settings,
    service: ProviderService,
    manifest: FixtureManifest,
    *,
    repeat: int,
    capabilities: Sequence[StageCapability] = ("asr", "llm", "tts"),
    tuning: TuningProfile | None = None,
    adapter_factory: AdapterFactory | None = None,
) -> tuple[RunDocument, list[SampleRecord]]:
    tuning = tuning or TuningProfile()
    factory = adapter_factory or default_adapter_factory
    settings.ensure_data_dir()
    samples: list[SampleRecord] = []
    if "asr" in capabilities:
        adapter = factory(service, Capability.ASR, tuning)
        for fixture in manifest.asr:
            wav_path = Path(fixture.path)
            if not wav_path.is_file():
                samples.append(
                    SampleRecord(
                        stage="asr",
                        fixture=fixture.name,
                        repeat=0,
                        ok=False,
                        error=f"ASR fixture missing: {wav_path}",
                    )
                )
                continue
            for iteration in range(repeat):
                samples.append(
                    await _asr_sample(adapter, wav_path, fixture.expected, iteration)
                )
    if "llm" in capabilities:
        adapter = factory(service, Capability.LLM, tuning)
        for prompt in manifest.llm_prompts:
            for iteration in range(repeat):
                samples.append(await _llm_sample(adapter, prompt, iteration))
    if "tts" in capabilities:
        adapter = factory(service, Capability.TTS, tuning)
        for sentence in manifest.tts_sentences:
            for iteration in range(repeat):
                samples.append(await _tts_sample(adapter, sentence, iteration))

    stages = {capability: summarize_samples(samples, capability) for capability in capabilities}
    ok_samples = sum(1 for sample in samples if sample.ok)
    status = "completed" if ok_samples or not samples else "failed"
    run_id = new_run_id()
    run = RunDocument(
        schema_version=1,
        run_id=run_id,
        created_at=_created_at(),
        track="stage",
        repeat=repeat,
        status=status,
        hardware=collect_hardware(service),
        tuning=tuning.to_dict(),
        fixtures=manifest.to_dict(),
        stages=stages,
        samples_path=f"{run_id}/samples.jsonl",
    )
    write_run(settings.data_dir, run, samples)
    return run, samples


def _created_at() -> str:
    return datetime.now(UTC).isoformat()
