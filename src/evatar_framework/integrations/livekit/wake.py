import logging
from collections.abc import Callable

from livekit import rtc

from ...core.config import WAKE_MODES

logger = logging.getLogger(__name__)


class WakeGateProcessor(rtc.FrameProcessor[rtc.AudioFrame]):
    """Agent-side browser wake gate.

    Sleeping input is replaced with silence, so VAD/STT only receive audio after
    the wake detector fires. The appliance path performs the same gate before
    publishing and does not use this processor.
    """

    def __init__(
        self,
        detector: Callable[[bytes], bool],
        *,
        mode: str,
        detector_window_samples: int = 1280,
        on_wake: Callable[[], None] | None = None,
    ) -> None:
        if mode not in WAKE_MODES:
            raise ValueError(f"unsupported wake mode: {mode}")
        self._detector = detector
        self._mode = mode
        self._on_wake = on_wake
        self._window_bytes = detector_window_samples * 2
        self._buffer = bytearray()
        self._enabled = mode != "disabled"
        self._awake = mode == "disabled"

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value

    @property
    def awake(self) -> bool:
        return self._awake

    def finish_turn(self) -> None:
        if self._mode == "wake_each_turn":
            self.sleep()

    def sleep(self) -> None:
        if self._mode == "disabled":
            return
        self._awake = False
        self._buffer.clear()

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        if not self._enabled:
            return frame
        if self._awake:
            return frame
        if frame.sample_rate != 16000 or frame.num_channels != 1:
            logger.error("wake gate requires 16 kHz mono input")
            return self._silence(frame)
        self._buffer.extend(frame.data.cast("B"))
        while len(self._buffer) >= self._window_bytes:
            window = bytes(self._buffer[: self._window_bytes])
            del self._buffer[: self._window_bytes]
            try:
                detected = self._detector(window)
            except Exception:
                logger.exception("wake detector failed")
                detected = False
            if detected:
                self._awake = True
                if self._on_wake is not None:
                    self._on_wake()
                return frame
        return self._silence(frame)

    @staticmethod
    def _silence(frame: rtc.AudioFrame) -> rtc.AudioFrame:
        return rtc.AudioFrame(
            data=bytes(frame.samples_per_channel * frame.num_channels * 2),
            sample_rate=frame.sample_rate,
            num_channels=frame.num_channels,
            samples_per_channel=frame.samples_per_channel,
        )

    def _close(self) -> None:
        self._buffer.clear()
        self._enabled = False
