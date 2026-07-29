import argparse
import json
import math
import random
import wave
from array import array
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AcousticReport:
    sample_rate: int
    samples: int
    erle_db: float
    noise_reduction_db: float
    near_end_attenuation_db: float
    output_rms_dbfs: float
    output_peak_dbfs: float


def read_pcm16_mono(path: Path) -> tuple[int, array[int]]:
    with wave.open(str(path), "rb") as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError(f"{path} must be mono PCM16")
        rate = source.getframerate()
        values = array("h")
        values.frombytes(source.readframes(source.getnframes()))
    return rate, values


def write_pcm16_mono(path: Path, sample_rate: int, samples: Sequence[int]) -> None:
    values = array("h", (max(-32768, min(32767, value)) for value in samples))
    with wave.open(str(path), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(sample_rate)
        target.writeframes(values.tobytes())


def _power(samples: Sequence[int]) -> float:
    if not samples:
        return 0.0
    return sum(float(value) * value for value in samples) / len(samples)


def _ratio_db(numerator: float, denominator: float) -> float:
    floor = 1e-12
    return 10 * math.log10(max(numerator, floor) / max(denominator, floor))


def _level_dbfs(samples: Sequence[int], *, peak: bool = False) -> float:
    amplitude = max((abs(value) for value in samples), default=0) if peak else math.sqrt(_power(samples))
    return 20 * math.log10(max(float(amplitude), 1e-12) / 32768.0)


def analyze(
    capture: Sequence[int],
    output: Sequence[int],
    *,
    near_end: Sequence[int] | None = None,
    noise_only: Sequence[int] | None = None,
    sample_rate: int = 48000,
) -> AcousticReport:
    count = min(len(capture), len(output))
    if count == 0:
        raise ValueError("acoustic inputs must contain samples")
    capture_slice = capture[:count]
    output_slice = output[:count]
    noise_input = capture_slice if noise_only is None else noise_only[:count]
    attenuation = 0.0
    if near_end is not None:
        near = near_end[:count]
        denominator = sum(float(value) * value for value in near)
        if denominator > 0:
            gain = abs(sum(float(a) * b for a, b in zip(output_slice, near, strict=False)) / denominator)
            attenuation = max(0.0, -20 * math.log10(max(gain, 1e-12)))
    return AcousticReport(
        sample_rate=sample_rate,
        samples=count,
        erle_db=_ratio_db(_power(capture_slice), _power(output_slice)),
        noise_reduction_db=_ratio_db(_power(noise_input), _power(output_slice)),
        near_end_attenuation_db=attenuation,
        output_rms_dbfs=_level_dbfs(output_slice),
        output_peak_dbfs=_level_dbfs(output_slice, peak=True),
    )


def build_echo_fixture(
    far_end: Sequence[int],
    near_end: Sequence[int],
    *,
    sample_rate: int = 48000,
    delay_ms: float = 80.0,
    drift_ppm: float = 0.0,
    echo_gain: float = 0.4,
    noise_dbfs: float = -50.0,
    seed: int = 0,
) -> array[int]:
    count = min(len(far_end), len(near_end))
    delay_samples = int(sample_rate * delay_ms / 1000)
    drift = 1.0 + drift_ppm / 1_000_000
    noise_peak = 32768 * (10 ** (noise_dbfs / 20))
    generator = random.Random(seed)
    mixed = array("h")
    for index in range(count):
        source = int((index - delay_samples) * drift)
        echo = far_end[source] * echo_gain if 0 <= source < len(far_end) else 0.0
        noise = generator.uniform(-noise_peak, noise_peak)
        value = round(near_end[index] + echo + noise)
        mixed.append(max(-32768, min(32767, value)))
    return mixed


def _load_matching(paths: Sequence[Path]) -> tuple[int, list[array[int]]]:
    loaded = [read_pcm16_mono(path) for path in paths]
    rates = {rate for rate, _ in loaded}
    if len(rates) != 1:
        raise ValueError("all WAV inputs must have the same sample rate")
    return loaded[0][0], [samples for _, samples in loaded]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic native-audio acoustic metrics")
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--near-end", type=Path)
    parser.add_argument("--noise-only", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    paths = [args.capture, args.output]
    if args.near_end:
        paths.append(args.near_end)
    if args.noise_only:
        paths.append(args.noise_only)
    rate, samples = _load_matching(paths)
    near = samples[2] if args.near_end else None
    noise_index = 3 if args.near_end else 2
    noise = samples[noise_index] if args.noise_only else None
    report = analyze(samples[0], samples[1], near_end=near, noise_only=noise, sample_rate=rate)
    args.report.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
