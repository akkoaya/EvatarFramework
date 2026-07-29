import asyncio
import os

import pytest

from evatar_framework.core.config import Settings
from evatar_framework.integrations.livekit.tokens import create_room_token

pytestmark = pytest.mark.skipif(
    os.getenv("EVATAR_FRAMEWORK_RUN_LIVEKIT_INTEGRATION") != "1",
    reason=(
        "set EVATAR_FRAMEWORK_RUN_LIVEKIT_INTEGRATION=1 with the local LiveKit server running"
    ),
)


@pytest.mark.asyncio
async def test_native_audio_track_crosses_real_local_room() -> None:
    rtc = pytest.importorskip("livekit.rtc")
    settings = Settings()
    publisher = rtc.Room()
    subscriber = rtc.Room()
    received: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()

    def on_track(track, _publication, _participant) -> None:
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return

        async def read_frame() -> None:
            stream = rtc.AudioStream(track, sample_rate=48000, num_channels=1, frame_size_ms=10)
            async for event in stream:
                if not received.done():
                    received.set_result(bytes(event.frame.data.cast("B")))
                break

        asyncio.create_task(read_frame())

    subscriber.on("track_subscribed", on_track)
    subscriber_token = create_room_token(
        settings,
        identity="agent-audio-smoke",
        client="native",
        wake_mode="continuous",
    )
    publisher_token = create_room_token(
        settings,
        identity="appliance-audio",
        client="native",
        wake_mode="continuous",
    )
    await subscriber.connect(settings.livekit_url, subscriber_token)
    await publisher.connect(settings.livekit_url, publisher_token)
    source = rtc.AudioSource(48000, 1, queue_size_ms=100)
    track = rtc.LocalAudioTrack.create_audio_track("processed-microphone", source)
    await publisher.local_participant.publish_track(track)
    try:
        for _ in range(10):
            await source.capture_frame(rtc.AudioFrame(bytes(960), 48000, 1, 480))
        assert len(await asyncio.wait_for(received, timeout=5)) == 960
    finally:
        await publisher.disconnect()
        await subscriber.disconnect()
