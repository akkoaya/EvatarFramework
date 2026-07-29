"""Native appliance audio participant for a LiveKit room."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from livekit import rtc

from ...core.audio import AudioFrame, AudioSource
from ...core.config import Settings
from ...core.errors import AudioContractError, DependencyUnavailable
from ...providers.wakeword.openwakeword import OpenWakeWordDetector
from ..livekit.tokens import create_room_token
from .gateway import ControlKind, NativeGatewayClient, PipeConnection
from .signals import (
    NativeSignal,
    NativeSignalKind,
    decode_native_signal,
    encode_native_signal,
)

logger = logging.getLogger(__name__)


class _NativeWakeGate:
    def __init__(self, detector: OpenWakeWordDetector) -> None:
        self._detector = detector
        self._resampler = rtc.AudioResampler(48000, 16000, num_channels=1)
        self._pcm = bytearray()

    def accept(self, frame: AudioFrame) -> bool:
        source = rtc.AudioFrame(frame.pcm, 48000, 1, 480)
        for output in self._resampler.push(source):
            self._pcm.extend(output.data.cast("B"))
        chunk_bytes = 1280 * 2
        while len(self._pcm) >= chunk_bytes:
            chunk = bytes(self._pcm[:chunk_bytes])
            del self._pcm[:chunk_bytes]
            if self._detector.accept_pcm(chunk) is not None:
                self._pcm.clear()
                return True
        return False


class _StreamPipe:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer

    async def readexactly(self, size: int) -> bytes:
        return await self._reader.readexactly(size)

    def write(self, data: bytes) -> None:
        self._writer.write(data)

    async def drain(self) -> None:
        await self._writer.drain()

    def close(self) -> None:
        self._writer.close()


async def open_windows_named_pipe(path: str) -> PipeConnection:
    """Open a named pipe through the Windows proactor event loop."""
    loop = asyncio.get_running_loop()
    create_pipe = getattr(loop, "create_pipe_connection", None)
    if create_pipe is None:
        raise RuntimeError("native audio named pipes require the Windows Proactor event loop")
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    transport, _ = await create_pipe(lambda: protocol, path)
    writer = asyncio.StreamWriter(transport, protocol, reader, loop)
    return _StreamPipe(reader, writer)


class ApplianceAudioParticipant:
    """Publishes processed gateway capture and renders subscribed room audio."""

    identity = "appliance-audio"

    def __init__(
        self,
        settings: Settings,
        token: str,
        *,
        gateway: NativeGatewayClient | None = None,
        wake_accept: Callable[[AudioFrame], bool] | None = None,
    ) -> None:
        if not settings.native_audio_enabled:
            raise ValueError("native audio is disabled")
        self._settings = settings
        self._token = token
        self._gateway = gateway or NativeGatewayClient(
            open_windows_named_pipe,
            queue_frames=settings.native_queue_frames,
        )
        self._wake_accept: Callable[[AudioFrame], bool]
        if wake_accept is None:
            wake_gate = _NativeWakeGate(
                OpenWakeWordDetector(settings.wake_word, settings.wake_threshold)
            )
            self._wake_accept = wake_gate.accept
        else:
            self._wake_accept = wake_accept
        self._room = rtc.Room()
        self._audio_source = rtc.AudioSource(48000, 1, queue_size_ms=200)
        self._tasks: set[asyncio.Task[None]] = set()
        self._awake = False

    async def run(self) -> None:
        self._room.on("track_subscribed", self._on_track_subscribed)
        self._room.on("data_received", self._on_data_received)
        await self._room.connect(self._settings.livekit_url, self._token)
        track = rtc.LocalAudioTrack.create_audio_track("processed-microphone", self._audio_source)
        options = rtc.TrackPublishOptions()
        options.source = rtc.TrackSource.SOURCE_MICROPHONE
        await self._room.local_participant.publish_track(track, options)
        try:
            while True:
                await self._gateway.connect_with_retry(
                    self._settings.native_capture_pipe,
                    self._settings.native_render_pipe,
                    self._settings.native_control_pipe,
                    initial_seconds=self._settings.native_reconnect_initial_seconds,
                    maximum_seconds=self._settings.native_reconnect_max_seconds,
                )
                self._awake = False
                control_task = asyncio.create_task(self._consume_gateway_control())
                try:
                    await self._publish_capture()
                except DependencyUnavailable:
                    logger.warning("native gateway disconnected; retrying the configured pipes")
                finally:
                    control_task.cancel()
                    await asyncio.gather(control_task, return_exceptions=True)
                    await self._gateway.close()
        finally:
            await self.close()

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._gateway.close()
        with suppress(Exception):
            await self._room.disconnect()

    async def _publish_capture(self) -> None:
        async for frame in self._gateway.capture_frames():
            if not self._awake:
                self._awake = self._wake_accept(frame)
                if not self._awake:
                    continue
                await self._publish_state(NativeSignalKind.WAKE_DETECTED, frame.stream_epoch)
            await self._audio_source.capture_frame(rtc.AudioFrame(frame.pcm, 48000, 1, 480))

    def _on_track_subscribed(self, track: rtc.Track, _publication: Any, participant: Any) -> None:
        expected_identity = self._settings.native_agent_identity
        is_agent = participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT
        if (
            participant.identity == self.identity
            or track.kind != rtc.TrackKind.KIND_AUDIO
            or (expected_identity is not None and participant.identity != expected_identity)
            or (expected_identity is None and not is_agent)
        ):
            return
        task = asyncio.create_task(self._render_track(track))
        self._tasks.add(task)
        task.add_done_callback(self._task_done)

    async def _render_track(self, track: rtc.Track) -> None:
        stream = rtc.AudioStream(track, sample_rate=48000, num_channels=1, frame_size_ms=10)
        sequence = 0
        async for event in stream:
            await self._gateway.submit_render(
                AudioFrame.from_pcm(
                    bytes(event.frame.data.cast("B")),
                    sequence,
                    AudioSource.TTS_PLAYBACK,
                    stream_epoch=self._gateway.stream_epoch,
                )
            )
            sequence += 1

    def _on_data_received(self, packet: Any) -> None:
        try:
            if packet.topic != self._settings.native_control_topic:
                return
            participant = packet.participant
            if participant is None:
                return
            expected_identity = self._settings.native_agent_identity
            if expected_identity is not None:
                if participant.identity != expected_identity:
                    return
            elif participant.kind != rtc.ParticipantKind.PARTICIPANT_KIND_AGENT:
                return
            signal = decode_native_signal(bytes(packet.data))
        except (AttributeError, TypeError, AudioContractError):
            return
        if signal.stream_epoch != self._gateway.stream_epoch:
            return
        if signal.kind is NativeSignalKind.INTERRUPTED:
            self._spawn(self._gateway.cancel_playback(signal.stream_epoch))
        elif signal.kind is NativeSignalKind.SESSION_SLEEP:
            self._awake = False
        elif signal.kind in {NativeSignalKind.PLAYBACK_STARTED, NativeSignalKind.PLAYBACK_STOPPED}:
            operation = (
                self._gateway.start_playback(signal.stream_epoch)
                if signal.kind is NativeSignalKind.PLAYBACK_STARTED
                else self._gateway.stop_playback(signal.stream_epoch)
            )
            self._spawn(operation)

    async def _consume_gateway_control(self) -> None:
        async for event in self._gateway.control_events():
            if event.kind is ControlKind.DEVICE_LOST:
                self._awake = False
                await self._publish_state(NativeSignalKind.GATEWAY_DEGRADED, event.stream_epoch)
            elif event.kind in {ControlKind.READY, ControlKind.DEVICE_RESTORED}:
                await self._publish_state(NativeSignalKind.GATEWAY_READY, event.stream_epoch)
            elif event.kind is ControlKind.PLAYBACK_CANCEL:
                await self._publish_state(NativeSignalKind.PLAYBACK_CANCEL, event.stream_epoch)

    def _spawn(self, awaitable: Any) -> None:
        task = asyncio.create_task(awaitable)
        self._tasks.add(task)
        task.add_done_callback(self._task_done)

    def _task_done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.warning("native audio background task failed: %s", task.exception())

    async def _publish_state(self, kind: NativeSignalKind, stream_epoch: int) -> None:
        await self._room.local_participant.publish_data(
            encode_native_signal(NativeSignal(kind, stream_epoch)),
            reliable=True,
            topic=self._settings.native_control_topic,
        )


async def _main() -> None:
    from ...core.config import get_settings

    settings = get_settings()
    token = create_room_token(
        settings,
        identity=ApplianceAudioParticipant.identity,
        client="native",
        wake_mode=settings.wake_mode,
    )
    await ApplianceAudioParticipant(settings, token).run()


if __name__ == "__main__":
    asyncio.run(_main())
