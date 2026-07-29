import asyncio
import json
import struct
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, ClassVar, Protocol

from ...core.audio import AudioFrame, AudioSource
from ...core.errors import AudioContractError, DependencyUnavailable
from ._protocol import NATIVE_PROTOCOL_VERSION


@dataclass(frozen=True, slots=True)
class GatewayProtocol:
    version: int = NATIVE_PROTOCOL_VERSION
    frame_bytes: int = 960
    sample_rate: int = 48000
    channels: int = 1

    magic: ClassVar[bytes] = b"EVAF"
    header: ClassVar[struct.Struct] = struct.Struct("<4sHHIHHIHHQQQ")

    def validate_frame(self, frame: AudioFrame) -> None:
        frame.validate()
        if frame.sample_rate != self.sample_rate or frame.channels != self.channels or len(frame.pcm) != self.frame_bytes:
            raise AudioContractError("frame does not match gateway protocol", details={"protocol": self.version})


class GatewayBridge:
    """IPC adapter boundary; named-pipe implementation is platform-specific."""

    def __init__(self, protocol: GatewayProtocol | None = None) -> None:
        self.protocol = protocol or GatewayProtocol()

    def encode(self, frame: AudioFrame) -> bytes:
        self.protocol.validate_frame(frame)
        header = self.protocol.header.pack(
            self.protocol.magic,
            self.protocol.version,
            self.protocol.header.size,
            len(frame.pcm),
            _SOURCE_TO_WIRE[frame.source],
            frame.flags,
            frame.sample_rate,
            frame.channels,
            480,
            frame.stream_epoch,
            frame.sequence,
            frame.timestamp_ns,
        )
        return header + frame.pcm

    def decode(self, payload: bytes) -> AudioFrame:
        if len(payload) < self.protocol.header.size:
            raise AudioContractError("gateway frame header is truncated")
        values = self.protocol.header.unpack_from(payload)
        magic, version, header_size, pcm_size, source_id, flags, rate, channels, samples, epoch, sequence, timestamp_ns = values
        if magic != self.protocol.magic or version != self.protocol.version:
            raise AudioContractError("gateway protocol mismatch", details={"version": version})
        if header_size != self.protocol.header.size or pcm_size != self.protocol.frame_bytes:
            raise AudioContractError("invalid gateway frame dimensions")
        if samples != 480 or len(payload) != header_size + pcm_size:
            raise AudioContractError("gateway frame must contain exactly 10 ms")
        try:
            source = _WIRE_TO_SOURCE[source_id]
        except KeyError as exc:
            raise AudioContractError("unknown gateway audio source", details={"source": source_id}) from exc
        frame = AudioFrame(bytes(payload[header_size:]), sequence, timestamp_ns, epoch, rate, channels, source, flags)
        self.protocol.validate_frame(frame)
        return frame


_SOURCE_TO_WIRE = {source: index for index, source in enumerate(AudioSource, start=1)}
_WIRE_TO_SOURCE = {value: key for key, value in _SOURCE_TO_WIRE.items()}


class ControlKind(StrEnum):
    HELLO = "hello"
    READY = "ready"
    STATUS = "status"
    PLAYBACK_CANCEL = "playback_cancel"
    DEVICE_LOST = "device_lost"
    DEVICE_RESTORED = "device_restored"
    STATS = "stats"
    SHUTDOWN = "shutdown"
    PLAYBACK_STARTED = "playback_started"
    PLAYBACK_STOPPED = "playback_stopped"
    WAKE = "wake"
    SLEEP = "sleep"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ControlMessage:
    kind: ControlKind
    stream_epoch: int
    payload: dict[str, object]


def encode_control(message: ControlMessage) -> bytes:
    if type(message.stream_epoch) is not int or message.stream_epoch < 0:
        raise AudioContractError("gateway control epoch must be a non-negative integer")
    body = json.dumps(
        {
            "version": NATIVE_PROTOCOL_VERSION,
            "kind": message.kind,
            "stream_epoch": message.stream_epoch,
            "payload": message.payload,
        },
        separators=(",", ":"),
    ).encode()
    return struct.pack("<I", len(body)) + body


def decode_control(body: bytes) -> ControlMessage:
    try:
        value: Any = json.loads(body)
        if not isinstance(value, dict) or value.get("version") != NATIVE_PROTOCOL_VERSION:
            raise ValueError("version")
        kind = ControlKind(value["kind"])
        epoch = value["stream_epoch"]
        payload = value.get("payload", {})
        if type(epoch) is not int or epoch < 0 or not isinstance(payload, dict):
            raise ValueError("shape")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise AudioContractError("invalid gateway control message") from exc
    return ControlMessage(kind, epoch, payload)


class PipeConnection(Protocol):
    async def readexactly(self, size: int) -> bytes: ...
    def write(self, data: bytes) -> None: ...
    async def drain(self) -> None: ...
    def close(self) -> None: ...


PipeConnector = Callable[[str], Awaitable[PipeConnection]]


class NativeGatewayClient:
    """Async protocol client; Windows pipe opening is injected for testability."""

    def __init__(self, connector: PipeConnector, *, queue_frames: int = 20) -> None:
        self._connector = connector
        self._capture_queue: asyncio.Queue[AudioFrame] = asyncio.Queue(queue_frames)
        self._render_queue: asyncio.Queue[AudioFrame] = asyncio.Queue(queue_frames)
        self._connections: list[PipeConnection] = []
        self._tasks: list[asyncio.Task[None]] = []
        self._control_queue: asyncio.Queue[ControlMessage] = asyncio.Queue(100)
        self._disconnected = asyncio.Event()
        self._epoch = -1
        self.capture_drops = 0
        self.render_drops = 0
        self._render_suspended = False

    @property
    def stream_epoch(self) -> int:
        return max(self._epoch, 0)

    async def connect(self, capture_pipe: str, render_pipe: str, control_pipe: str) -> None:
        await self.close()
        self._disconnected.clear()
        self._epoch = -1
        self._render_suspended = False
        for queue in (self._capture_queue, self._render_queue, self._control_queue):
            while not queue.empty():
                queue.get_nowait()
        opened: list[PipeConnection] = []
        try:
            for path in (capture_pipe, render_pipe, control_pipe):
                opened.append(await self._connector(path))
        except BaseException:
            for connection in opened:
                connection.close()
            raise
        capture, render, control = opened
        self._connections = [capture, render, control]
        control.write(encode_control(ControlMessage(ControlKind.HELLO, 0, {"client": "python"})))
        await control.drain()
        self._tasks = [
            asyncio.create_task(self._capture_loop(capture)),
            asyncio.create_task(self._render_loop(render)),
            asyncio.create_task(self._control_loop(control)),
        ]
        for task in self._tasks:
            task.add_done_callback(self._task_finished)

    async def connect_with_retry(
        self,
        capture_pipe: str,
        render_pipe: str,
        control_pipe: str,
        *,
        initial_seconds: float = 0.25,
        maximum_seconds: float = 5.0,
    ) -> None:
        delay = initial_seconds
        while True:
            try:
                await self.connect(capture_pipe, render_pipe, control_pipe)
                return
            except (OSError, RuntimeError, asyncio.IncompleteReadError):
                await self.close()
                await asyncio.sleep(delay)
                delay = min(delay * 2, maximum_seconds)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        for connection in self._connections:
            connection.close()
        self._tasks.clear()
        self._connections.clear()

    async def wait_disconnected(self) -> None:
        await self._disconnected.wait()

    async def capture_frames(self) -> AsyncIterator[AudioFrame]:
        while True:
            if self._disconnected.is_set() and self._capture_queue.empty():
                raise DependencyUnavailable("native audio gateway disconnected")
            try:
                yield await asyncio.wait_for(self._capture_queue.get(), timeout=0.25)
            except TimeoutError:
                continue

    async def control_events(self) -> AsyncIterator[ControlMessage]:
        while True:
            if self._disconnected.is_set() and self._control_queue.empty():
                raise DependencyUnavailable("native audio gateway control pipe disconnected")
            try:
                yield await asyncio.wait_for(self._control_queue.get(), timeout=0.25)
            except TimeoutError:
                continue

    async def submit_render(self, frame: AudioFrame) -> None:
        if self._render_suspended:
            return
        if self._render_queue.full():
            while not self._render_queue.empty():
                self._render_queue.get_nowait()
            self.render_drops += 1
            self._render_suspended = True
            await self.send_control(
                ControlMessage(
                    ControlKind.PLAYBACK_CANCEL,
                    frame.stream_epoch,
                    {"reason": "python_render_backpressure"},
                )
            )
            return
        self._render_queue.put_nowait(frame)

    async def cancel_playback(self, stream_epoch: int) -> None:
        self._render_suspended = True
        while not self._render_queue.empty():
            self._render_queue.get_nowait()
        await self.send_control(ControlMessage(ControlKind.PLAYBACK_CANCEL, stream_epoch, {}))

    async def start_playback(self, stream_epoch: int) -> None:
        while not self._render_queue.empty():
            self._render_queue.get_nowait()
        self._render_suspended = False
        await self.send_control(ControlMessage(ControlKind.PLAYBACK_STARTED, stream_epoch, {}))

    async def stop_playback(self, stream_epoch: int) -> None:
        self._render_suspended = True
        while not self._render_queue.empty():
            self._render_queue.get_nowait()
        await self.send_control(ControlMessage(ControlKind.PLAYBACK_STOPPED, stream_epoch, {}))

    async def send_control(self, message: ControlMessage) -> None:
        if len(self._connections) != 3:
            raise DependencyUnavailable("native audio gateway control pipe is disconnected")
        control = self._connections[2]
        control.write(encode_control(message))
        await control.drain()

    async def _capture_loop(self, pipe: PipeConnection) -> None:
        bridge = GatewayBridge()
        header_size = bridge.protocol.header.size
        while True:
            header = await pipe.readexactly(header_size)
            unpacked = bridge.protocol.header.unpack(header)
            pcm_size = unpacked[3]
            if pcm_size != bridge.protocol.frame_bytes:
                raise AudioContractError("invalid capture payload size")
            frame = bridge.decode(header + await pipe.readexactly(pcm_size))
            if frame.stream_epoch < self._epoch:
                continue
            if frame.stream_epoch > self._epoch:
                self._epoch = frame.stream_epoch
                while not self._capture_queue.empty():
                    self._capture_queue.get_nowait()
            if self._capture_queue.full():
                self._capture_queue.get_nowait()
                self.capture_drops += 1
            self._capture_queue.put_nowait(frame)

    async def _render_loop(self, pipe: PipeConnection) -> None:
        bridge = GatewayBridge()
        while True:
            frame = await self._render_queue.get()
            pipe.write(bridge.encode(frame))
            await pipe.drain()

    async def _control_loop(self, pipe: PipeConnection) -> None:
        while True:
            body_size = struct.unpack("<I", await pipe.readexactly(4))[0]
            if body_size == 0 or body_size > 64 * 1024:
                raise AudioContractError("invalid gateway control record length")
            event = decode_control(await pipe.readexactly(body_size))
            if (
                event.kind in {ControlKind.READY, ControlKind.DEVICE_RESTORED}
                and event.stream_epoch > self._epoch
            ):
                self._epoch = event.stream_epoch
                while not self._capture_queue.empty():
                    self._capture_queue.get_nowait()
            if self._control_queue.full():
                self._control_queue.get_nowait()
            self._control_queue.put_nowait(event)

    def _task_finished(self, task: asyncio.Task[None]) -> None:
        if not task.cancelled():
            self._disconnected.set()
