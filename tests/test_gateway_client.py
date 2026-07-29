import asyncio

import pytest

from evatar_framework.core.audio import AudioFrame
from evatar_framework.integrations.native_audio.gateway import (
    ControlKind,
    ControlMessage,
    GatewayBridge,
    NativeGatewayClient,
    encode_control,
)


class FakePipe:
    def __init__(self, incoming: bytes = b"") -> None:
        self.reader = asyncio.StreamReader()
        self.reader.feed_data(incoming)
        self.written = bytearray()
        self.closed = False

    async def readexactly(self, size: int) -> bytes:
        return await self.reader.readexactly(size)

    def write(self, data: bytes) -> None:
        self.written.extend(data)

    async def drain(self) -> None:
        await asyncio.sleep(0)

    def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_client_discards_old_epochs_and_capture_pressure() -> None:
    bridge = GatewayBridge()
    incoming = b"".join(
        bridge.encode(AudioFrame.from_pcm(bytes([sequence]) * 960, sequence, stream_epoch=epoch))
        for epoch, sequence in [(1, 0), (1, 1), (2, 0), (1, 2), (2, 1), (2, 2)]
    )
    pipes = {"capture": FakePipe(incoming), "render": FakePipe(), "control": FakePipe()}

    async def connect(name: str) -> FakePipe:
        return pipes[name]

    client = NativeGatewayClient(connect, queue_frames=2)
    await client.connect("capture", "render", "control")
    await asyncio.sleep(0.01)
    assert client.stream_epoch == 2
    assert client.capture_drops == 1
    first = await anext(client.capture_frames())
    second = await anext(client.capture_frames())
    assert (first.stream_epoch, first.sequence) == (2, 1)
    assert (second.stream_epoch, second.sequence) == (2, 2)
    await client.close()


@pytest.mark.asyncio
async def test_render_pressure_drops_oldest_and_cancel_isolated_to_control() -> None:
    pipes = {"capture": FakePipe(), "render": FakePipe(), "control": FakePipe()}

    async def connect(name: str) -> FakePipe:
        return pipes[name]

    client = NativeGatewayClient(connect, queue_frames=2)
    await client.connect("capture", "render", "control")
    client._tasks[1].cancel()
    await asyncio.gather(client._tasks[1], return_exceptions=True)
    for sequence in range(3):
        await client.submit_render(AudioFrame.from_pcm(bytes(960), sequence))
    assert client.render_drops == 1
    await client.cancel_playback(4)
    assert not pipes["render"].written
    assert pipes["control"].written
    await client.close()


@pytest.mark.asyncio
async def test_control_reader_updates_epoch_and_exposes_telemetry() -> None:
    event = ControlMessage(ControlKind.DEVICE_RESTORED, 7, {"endpoint": "configured"})
    pipes = {"capture": FakePipe(), "render": FakePipe(), "control": FakePipe(encode_control(event))}

    async def connect(name: str) -> FakePipe:
        return pipes[name]

    client = NativeGatewayClient(connect)
    await client.connect("capture", "render", "control")
    received = await anext(client.control_events())
    assert received == event
    assert client.stream_epoch == 7
    await client.close()
