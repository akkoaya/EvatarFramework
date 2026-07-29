import argparse
import asyncio
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic, monotonic_ns

from ..core.config import Settings
from ..core.errors import DependencyUnavailable
from ..integrations.native_audio.client import open_windows_named_pipe
from ..integrations.native_audio.gateway import ControlKind, NativeGatewayClient


@dataclass(frozen=True, slots=True)
class SoakReport:
    duration_seconds: float
    capture_frames: int
    sequence_gaps: int
    reconnects: int
    ipc_latency_p95_ms: float
    gateway_capture_drops: int
    gateway_render_drops: int
    gateway_underruns: int
    process_rss_growth_bytes: int


def _percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]


def _rss() -> int:
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return 0
    return int(psutil.Process().memory_info().rss)


async def run_soak(settings: Settings, duration_seconds: float) -> SoakReport:
    client = NativeGatewayClient(open_windows_named_pipe, queue_frames=settings.native_queue_frames)
    started = monotonic()
    rss_started = _rss()
    frames = 0
    gaps = 0
    reconnects = 0
    latency_samples: list[float] = []
    last_sequence: dict[int, int] = {}
    stats = {"capture_drops": 0, "render_drops": 0, "underruns": 0}

    async def consume_control() -> None:
        async for event in client.control_events():
            if event.kind is ControlKind.STATS:
                for key in stats:
                    value = event.payload.get(key)
                    if isinstance(value, int):
                        stats[key] = value

    try:
        while monotonic() - started < duration_seconds:
            await client.connect_with_retry(
                settings.native_capture_pipe,
                settings.native_render_pipe,
                settings.native_control_pipe,
                initial_seconds=settings.native_reconnect_initial_seconds,
                maximum_seconds=settings.native_reconnect_max_seconds,
            )
            reconnects += 1
            control = asyncio.create_task(consume_control())
            try:
                async for frame in client.capture_frames():
                    previous = last_sequence.get(frame.stream_epoch)
                    if previous is not None and frame.sequence > previous + 1:
                        gaps += frame.sequence - previous - 1
                    last_sequence[frame.stream_epoch] = frame.sequence
                    frames += 1
                    if frames % 10 == 0:
                        latency_samples.append(max(0.0, (monotonic_ns() - frame.timestamp_ns) / 1_000_000))
                    if monotonic() - started >= duration_seconds:
                        break
            except DependencyUnavailable:
                pass
            finally:
                control.cancel()
                await asyncio.gather(control, return_exceptions=True)
                await client.close()
    finally:
        await client.close()

    return SoakReport(
        duration_seconds=monotonic() - started,
        capture_frames=frames,
        sequence_gaps=gaps,
        reconnects=max(0, reconnects - 1),
        ipc_latency_p95_ms=_percentile_95(latency_samples),
        gateway_capture_drops=stats["capture_drops"],
        gateway_render_drops=stats["render_drops"],
        gateway_underruns=stats["underruns"],
        process_rss_growth_bytes=max(0, _rss() - rss_started),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor the native gateway for a bounded soak run")
    parser.add_argument("--duration-seconds", type=float, default=7200)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if args.duration_seconds <= 0:
        parser.error("duration must be positive")
    report = asyncio.run(run_soak(Settings(), args.duration_seconds))
    args.report.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
