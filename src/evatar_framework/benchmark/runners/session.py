"""Scripted LiveKit session benchmark publishing a fixed WAV audio track."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from ...core.config import Settings
from ...core.events import SessionEvent, decode_session_event
from ...integrations.livekit.tokens import create_room_token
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
from ..tuning import TuningProfile

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SessionMetrics:
    asr_first_response_ms: float | None
    llm_first_response_ms: float | None
    tts_first_response_ms: float | None
    end_to_end_ms: float | None
    asr_final_text: str
    llm_text: str
    ok: bool
    error: str | None = None


class SessionDriver(Protocol):
    async def run_once(
        self, wav_path: Path, timeout_seconds: float
    ) -> Sequence[SessionEvent]: ...


class LiveKitSessionDriver:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def run_once(
        self, wav_path: Path, timeout_seconds: float
    ) -> Sequence[SessionEvent]:
        from livekit import rtc

        rate, samples = read_pcm16_mono(wav_path)
        if rate != ASR_SAMPLE_RATE:
            raise ValueError(f"session fixture must be {ASR_SAMPLE_RATE} Hz mono PCM16")
        identity = f"benchmark-{uuid4().hex[:10]}"
        room_name = f"{self.settings.livekit_room}-benchmark-{uuid4().hex[:10]}"
        token = create_room_token(
            self.settings,
            identity=identity,
            client="browser",
            wake_mode="disabled",
            room=room_name,
        )
        room = rtc.Room()
        events: list[SessionEvent] = []
        completed = asyncio.Event()

        def on_data_received(packet: Any) -> None:
            data = getattr(packet, "data", packet)
            try:
                event = decode_session_event(bytes(data))
            except Exception:  # noqa: BLE001 - ignore unrelated room data
                return
            events.append(event)
            if event.name in {"playback_started", "closed"}:
                completed.set()

        room.on("data_received", on_data_received)
        try:
            await room.connect(self.settings.livekit_public_url, token)
            source = rtc.AudioSource(rate, 1)
            track = rtc.LocalAudioTrack.create_audio_track("benchmark-audio", source)
            await room.local_participant.publish_track(
                track,
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
            )
            frame = rtc.AudioFrame(
                data=samples.tobytes(),
                sample_rate=rate,
                num_channels=1,
                samples_per_channel=len(samples),
            )
            await source.capture_frame(frame)
            try:
                await asyncio.wait_for(completed.wait(), timeout_seconds)
            except TimeoutError:
                pass
        finally:
            try:
                await room.disconnect()
            except Exception:
                logger.debug("session disconnect failed", exc_info=True)
        return events


def _timestamp_ms(event: SessionEvent) -> float | None:
    try:
        return event.timestamp.timestamp() * 1000
    except (AttributeError, OSError, ValueError):
        return None


def collect_session_metrics(events: Sequence[SessionEvent]) -> SessionMetrics:
    speech_ended_ms: float | None = None
    playback_started_ms: float | None = None
    asr_first: float | None = None
    llm_first: float | None = None
    tts_first: float | None = None
    asr_final = ""
    llm_text = ""
    for event in events:
        if event.name == "speech_ended":
            speech_ended_ms = _timestamp_ms(event)
        elif event.name == "playback_started":
            playback_started_ms = _timestamp_ms(event)
        elif event.kind == "metric" and event.name == "pipeline_metric":
            component = event.payload.get("component")
            value = event.payload.get("first_response_ms")
            if isinstance(value, int | float) and isinstance(component, str):
                if component == "asr" and asr_first is None:
                    asr_first = float(value)
                elif component == "llm" and llm_first is None:
                    llm_first = float(value)
                elif component == "tts" and tts_first is None:
                    tts_first = float(value)
        elif event.kind == "transcript":
            text = event.payload.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            role = event.payload.get("role")
            if event.name == "transcript_final" and role == "user":
                asr_final = text.strip()
            elif role == "assistant" and (event.name == "transcript_final" or not llm_text):
                llm_text = text.strip()
    end_to_end_ms = (
        (playback_started_ms - speech_ended_ms)
        if speech_ended_ms is not None and playback_started_ms is not None
        else None
    )
    ok = bool(asr_final) and llm_first is not None and tts_first is not None
    return SessionMetrics(
        asr_first_response_ms=asr_first,
        llm_first_response_ms=llm_first,
        tts_first_response_ms=tts_first,
        end_to_end_ms=round(end_to_end_ms, 2) if end_to_end_ms is not None else None,
        asr_final_text=asr_final,
        llm_text=llm_text,
        ok=ok,
        error=None if ok else "missing session signals",
    )


async def run_session_benchmark(
    settings: Settings,
    manifest: FixtureManifest,
    *,
    repeat: int,
    timeout_seconds: float = 30.0,
    tuning: TuningProfile | None = None,
    driver: SessionDriver | None = None,
) -> tuple[RunDocument, list[SampleRecord]]:
    settings.ensure_data_dir()
    driver = driver or LiveKitSessionDriver(settings)
    tuning = tuning or TuningProfile()
    samples: list[SampleRecord] = []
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
            started = time.perf_counter()
            events = await driver.run_once(wav_path, timeout_seconds)
            metrics = collect_session_metrics(events)
            duration_ms = (time.perf_counter() - started) * 1000
            asr_ok = metrics.ok
            samples.extend(
                (
                    SampleRecord(
                        stage="asr",
                        fixture=fixture.name,
                        repeat=iteration,
                        first_response_ms=metrics.asr_first_response_ms,
                        duration_ms=round(duration_ms, 2),
                        ok=asr_ok,
                        error=None if asr_ok else "missing or mismatched ASR transcript",
                        extra={
                            "transcript": metrics.asr_final_text,
                            "expected": fixture.expected,
                            "expected_match": transcript_matches(
                                metrics.asr_final_text, fixture.expected
                            ),
                        },
                    ),
                    SampleRecord(
                        stage="llm",
                        fixture=fixture.name,
                        repeat=iteration,
                        first_response_ms=metrics.llm_first_response_ms,
                        duration_ms=round(duration_ms, 2),
                        ok=metrics.llm_first_response_ms is not None,
                        error=None if metrics.llm_first_response_ms is not None else "missing LLM TTFT",
                        extra={"text": metrics.llm_text},
                    ),
                    SampleRecord(
                        stage="tts",
                        fixture=fixture.name,
                        repeat=iteration,
                        first_response_ms=metrics.tts_first_response_ms,
                        duration_ms=round(duration_ms, 2),
                        ok=metrics.tts_first_response_ms is not None,
                        error=None if metrics.tts_first_response_ms is not None else "missing TTS TTFB",
                    ),
                    SampleRecord(
                        stage="end_to_end",
                        fixture=fixture.name,
                        repeat=iteration,
                        duration_ms=metrics.end_to_end_ms,
                        ok=metrics.end_to_end_ms is not None,
                        error=None if metrics.end_to_end_ms is not None else "missing end-to-end signal",
                    ),
                )
            )

    stages = {
        stage: summarize_samples(samples, stage)
        for stage in ("asr", "llm", "tts", "end_to_end")
    }
    ok_samples = sum(1 for sample in samples if sample.ok)
    run_id = new_run_id()
    run = RunDocument(
        schema_version=1,
        run_id=run_id,
        created_at=datetime.now(UTC).isoformat(),
        track="session",
        repeat=repeat,
        status="completed" if ok_samples or not samples else "failed",
        hardware=collect_hardware(None),
        tuning=tuning.to_dict(),
        fixtures=manifest.to_dict(),
        stages=stages,
        samples_path=f"{run_id}/samples.jsonl",
    )
    write_run(settings.data_dir, run, samples)
    return run, samples
