"""Fixed audio/text fixtures used by stage and session benchmarks."""

from __future__ import annotations

import io
import json
import struct
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..providers.service import ProviderService
from ..tooling.acoustic import read_pcm16_mono, write_pcm16_mono

FIXTURES_FILE = "fixtures.json"
ASR_SAMPLE_RATE = 16000


@dataclass(frozen=True, slots=True)
class AsrFixture:
    name: str
    path: str
    expected: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "path": self.path, "expected": self.expected}


@dataclass(frozen=True, slots=True)
class FixtureManifest:
    asr: tuple[AsrFixture, ...]
    llm_prompts: tuple[str, ...]
    tts_sentences: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "asr": [item.to_dict() for item in self.asr],
            "llm": list(self.llm_prompts),
            "tts": list(self.tts_sentences),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> FixtureManifest:
        asr = payload.get("asr", ())
        if not isinstance(asr, list):
            raise TypeError("fixture manifest asr must be a list")
        llm = payload.get("llm", ())
        tts = payload.get("tts", ())
        if not isinstance(llm, list) or not isinstance(tts, list):
            raise TypeError("fixture manifest llm/tts must be lists")
        return cls(
            asr=tuple(
                AsrFixture(
                    name=str(item["name"]),
                    path=str(item["path"]),
                    expected=str(item.get("expected", "")),
                )
                for item in asr
                if isinstance(item, dict)
            ),
            llm_prompts=tuple(str(value) for value in llm),
            tts_sentences=tuple(str(value) for value in tts),
        )


def default_fixtures(data_dir: Path) -> FixtureManifest:
    base = data_dir / "benchmark" / "fixtures"
    return FixtureManifest(
        asr=(
            AsrFixture(
                "zh_hello",
                str(base / "asr" / "zh_hello.wav"),
                "今天天气不错，适合出门走走。",
            ),
            AsrFixture(
                "zh_numbers",
                str(base / "asr" / "zh_numbers.wav"),
                "一二三四五六七八九十",
            ),
        ),
        llm_prompts=(
            "用一句话介绍你自己。",
            "请用不超过十个字回答：今天适合做什么？",
        ),
        tts_sentences=(
            "你好，我是本地语音助手。",
            "今天天气不错，适合出门走走。",
        ),
    )


def fixtures_path(data_dir: Path) -> Path:
    return data_dir / "benchmark" / FIXTURES_FILE


def write_fixtures(data_dir: Path, manifest: FixtureManifest) -> Path:
    path = fixtures_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def load_fixtures(data_dir: Path) -> FixtureManifest:
    path = fixtures_path(data_dir)
    if not path.is_file():
        raise FileNotFoundError(
            f"fixture manifest missing at {path}; run `benchmark init` first"
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid fixture manifest {path}") from exc
    if not isinstance(payload, dict):
        raise TypeError(f"invalid fixture manifest {path}")
    return FixtureManifest.from_dict(payload)


def asr_audio_duration_ms(path: Path) -> int:
    rate, samples = read_pcm16_mono(path)
    return round(len(samples) * 1000 / rate)


def validate_asr_wav(path: Path) -> int:
    rate, _ = read_pcm16_mono(path)
    if rate != ASR_SAMPLE_RATE:
        raise ValueError(
            f"ASR fixture must be {ASR_SAMPLE_RATE} Hz mono PCM16: {path} is {rate} Hz"
        )
    return asr_audio_duration_ms(path)


def write_pcm_wav(path: Path, pcm: bytes, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(pcm)


def write_sine_fixture(path: Path, sample_rate: int = ASR_SAMPLE_RATE) -> None:
    """Deterministic placeholder so a benchmark can be exercised end-to-end."""
    samples = [
        round(32767 * 0.2 * (1 if (index // 800) % 2 == 0 else -1))
        for index in range(sample_rate * 2)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_pcm16_mono(path, sample_rate, samples)


def pcm_to_wav_bytes(pcm: bytes, sample_rate: int) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(pcm)
    return output.getvalue()


def transcript_matches(transcript: str, expected: str) -> bool:
    if not expected.strip():
        return bool(transcript.strip())
    normalized = "".join(transcript.lower().split())
    return "".join(expected.lower().split()) in normalized


def _audio_frame_pcm(audio: Any) -> tuple[bytes, int] | None:
    frame = getattr(audio, "frame", None)
    data = getattr(frame, "data", None)
    rate = getattr(frame, "sample_rate", None)
    if isinstance(data, (bytes, memoryview)) and isinstance(rate, int) and rate > 0:
        return bytes(data), rate
    return None


def normalize_pcm_peak(pcm: bytes, target_peak: float = 0.6) -> bytes:
    """Gain-normalize PCM16 so quiet TTS fixtures pass ASR energy gates."""
    if not pcm or len(pcm) % 2:
        return pcm
    count = len(pcm) // 2
    samples = struct.unpack(f"<{count}h", pcm)
    peak = max((abs(sample) for sample in samples), default=0)
    if peak == 0:
        return pcm
    gain = target_peak * 32768 / peak
    if abs(gain - 1.0) < 0.001:
        return pcm
    normalized = [max(-32768, min(32767, round(sample * gain))) for sample in samples]
    return struct.pack(f"<{count}h", *normalized)


async def synth_asr_fixtures(
    settings: Any,
    service: ProviderService,
    manifest: FixtureManifest,
    *,
    min_seconds: float = 1.0,
    force: bool = False,
) -> list[tuple[str, str]]:
    """Generate missing ASR fixtures by synthesizing their expected transcript."""
    from livekit import rtc

    from ..integrations.livekit.providers import resolve_livekit_tts

    adapter = resolve_livekit_tts(service)
    results: list[tuple[str, str]] = []
    for fixture in manifest.asr:
        path = Path(fixture.path)
        if path.is_file() and not force:
            results.append((fixture.name, "exists"))
            continue
        if not fixture.expected.strip():
            results.append((fixture.name, "skipped"))
            continue
        stream = adapter.synthesize(fixture.expected)
        chunks: list[bytes] = []
        rate = 16000
        try:
            async for audio in stream:
                parsed = _audio_frame_pcm(audio)
                if parsed is not None:
                    chunk, rate = parsed
                    chunks.append(chunk)
        finally:
            close = getattr(stream, "aclose", None)
            if callable(close):
                await close()
        pcm = b"".join(chunks)
        if not pcm:
            results.append((fixture.name, "failed:no audio"))
            continue
        if rate != ASR_SAMPLE_RATE:
            source = rtc.AudioFrame(
                data=pcm,
                sample_rate=rate,
                num_channels=1,
                samples_per_channel=len(pcm) // 2,
            )
            resampler = rtc.AudioResampler(
                input_rate=rate, output_rate=ASR_SAMPLE_RATE
            )
            converted = [*resampler.push(source), *resampler.flush()]
            pcm = b"".join(bytes(item.data) for item in converted)
        pcm = normalize_pcm_peak(pcm)
        duration = len(pcm) / 2 / ASR_SAMPLE_RATE
        if duration < min_seconds:
            results.append((fixture.name, f"failed:too short ({duration:.2f}s)"))
            continue
        write_pcm_wav(path, pcm, ASR_SAMPLE_RATE)
        results.append((fixture.name, "ok"))
    return results
