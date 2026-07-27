from dataclasses import dataclass
from enum import StrEnum
from time import monotonic_ns

from .errors import AudioContractError


class AudioSource(StrEnum):
    MICROPHONE = "microphone"
    RENDER_REFERENCE = "render_reference"
    TTS_PLAYBACK = "tts_playback"


@dataclass(frozen=True, slots=True)
class AudioFrame:
    pcm: bytes
    sequence: int
    timestamp_ns: int
    stream_epoch: int = 0
    sample_rate: int = 48000
    channels: int = 1
    source: AudioSource = AudioSource.MICROPHONE
    flags: int = 0

    @classmethod
    def from_pcm(
        cls,
        pcm: bytes,
        sequence: int,
        source: AudioSource = AudioSource.MICROPHONE,
        *,
        stream_epoch: int = 0,
        timestamp_ns: int | None = None,
        flags: int = 0,
    ) -> "AudioFrame":
        frame = cls(
            pcm=pcm,
            sequence=sequence,
            timestamp_ns=monotonic_ns() if timestamp_ns is None else timestamp_ns,
            stream_epoch=stream_epoch,
            source=source,
            flags=flags,
        )
        frame.validate()
        return frame

    def validate(self) -> None:
        if self.sample_rate != 48000 or self.channels != 1:
            raise AudioContractError("audio must be 48 kHz mono", details={"sample_rate": self.sample_rate, "channels": self.channels})
        if len(self.pcm) != 960:  # 480 samples * 2 bytes at 10 ms / 48 kHz
            raise AudioContractError("audio frame must contain exactly 10 ms of PCM16", details={"bytes": len(self.pcm)})
        if self.sequence < 0:
            raise AudioContractError("audio sequence must be non-negative")
        if self.stream_epoch < 0:
            raise AudioContractError("audio stream epoch must be non-negative")
        if self.timestamp_ns < 0:
            raise AudioContractError("audio timestamp must be non-negative")
        if not 0 <= self.flags <= 0xFFFF:
            raise AudioContractError("audio flags must fit an unsigned 16-bit integer")
