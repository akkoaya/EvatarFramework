from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class WakeEvent:
    keyword: str
    score: float
    source: str


class WakeDetector:
    """Adapter boundary; the openWakeWord implementation is optional at import time."""

    def __init__(self, keyword: str, threshold: float = 0.5) -> None:
        self.keyword = keyword
        self.threshold = threshold

    def accept_score(self, score: float, *, source: str = "agent") -> WakeEvent | None:
        if score >= self.threshold:
            return WakeEvent(self.keyword, score, source)
        return None


class OpenWakeWordDetector(WakeDetector):
    """Lazy wrapper around openwakeword; PCM model execution stays off import paths."""

    def __init__(self, keyword: str, threshold: float = 0.5, model_path: str | None = None) -> None:
        super().__init__(keyword, threshold)
        self.model_path = model_path
        self._model: Any = None

    def load(self) -> None:
        try:
            from openwakeword.model import Model  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError("openwakeword is not installed") from exc
        selected_model = self.model_path or self.keyword
        try:
            self._model = Model(wakeword_models=[selected_model], inference_framework="onnx")
        except ValueError as exc:
            raise RuntimeError(
                f"wake model '{selected_model}' is unavailable; run "
                "`python -m evatar_framework.tooling.models download-wake "
                f"--name {self.keyword}` during setup"
            ) from exc

    def accept_pcm(self, pcm16_16khz: bytes) -> WakeEvent | None:
        if self._model is None:
            self.load()
        import numpy as np

        scores = self._model.predict(np.frombuffer(pcm16_16khz, dtype=np.int16))
        score = max((float(value) for value in scores.values()), default=0.0)
        return self.accept_score(score, source="openwakeword")
