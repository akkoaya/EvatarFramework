from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ...core.errors import ConfigurationError, DependencyUnavailable


@dataclass(frozen=True)
class ParaformerResult:
    request_id: str
    text: str
    final: bool


class ParaformerSession:
    def __init__(self, recognizer: Any, sample_rate: int) -> None:
        self._recognizer = recognizer
        self._sample_rate = sample_rate
        self._stream = recognizer.create_stream()
        self._request_id = uuid.uuid4().hex
        self._last_text = ""

    @property
    def request_id(self) -> str:
        return self._request_id

    def accept_pcm16(self, pcm: bytes) -> list[ParaformerResult]:
        if len(pcm) % 2:
            raise ValueError("PCM16 payload length must be even")
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        self._stream.accept_waveform(self._sample_rate, samples)
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
        events = self._changed_partial()
        if self._recognizer.is_endpoint(self._stream):
            events.extend(self._finish(reset=True))
        return events

    def flush(self) -> list[ParaformerResult]:
        tail = np.zeros(int(self._sample_rate * 0.3), dtype=np.float32)
        self._stream.accept_waveform(self._sample_rate, tail)
        self._stream.input_finished()
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
        return self._finish(reset=False)

    def _changed_partial(self) -> list[ParaformerResult]:
        text = self._recognizer.get_result(self._stream).strip()
        if not text or text == self._last_text:
            return []
        self._last_text = text
        return [ParaformerResult(self._request_id, text, False)]

    def _finish(self, *, reset: bool) -> list[ParaformerResult]:
        text = self._recognizer.get_result(self._stream).strip()
        events = [ParaformerResult(self._request_id, text, True)] if text else []
        if reset:
            self._recognizer.reset(self._stream)
        else:
            self._stream = self._recognizer.create_stream()
        self._request_id = uuid.uuid4().hex
        self._last_text = ""
        return events


class ParaformerEngine:
    def __init__(self, recognizer: Any, *, sample_rate: int = 16000) -> None:
        self._recognizer = recognizer
        self.sample_rate = sample_rate

    @classmethod
    def from_environment(cls) -> ParaformerEngine:
        try:
            import sherpa_onnx  # type: ignore[import-untyped]
        except ImportError as exc:
            raise DependencyUnavailable("sherpa-onnx is required by the ASR worker") from exc

        model_dir = Path(os.getenv("EVATAR_FRAMEWORK_ASR_MODEL_DIR", "/models/paraformer"))
        encoder = Path(
            os.getenv("EVATAR_FRAMEWORK_ASR_ENCODER", str(model_dir / "encoder.int8.onnx"))
        )
        decoder = Path(
            os.getenv("EVATAR_FRAMEWORK_ASR_DECODER", str(model_dir / "decoder.int8.onnx"))
        )
        tokens = Path(os.getenv("EVATAR_FRAMEWORK_ASR_TOKENS", str(model_dir / "tokens.txt")))
        missing = [path for path in (encoder, decoder, tokens) if not path.is_file()]
        if missing:
            raise ConfigurationError(f"Streaming Paraformer files are missing: {missing}")
        sample_rate = int(os.getenv("EVATAR_FRAMEWORK_ASR_SAMPLE_RATE", "16000"))
        threads = int(os.getenv("EVATAR_FRAMEWORK_ASR_THREADS", "4"))
        recognizer = sherpa_onnx.OnlineRecognizer.from_paraformer(
            tokens=str(tokens),
            encoder=str(encoder),
            decoder=str(decoder),
            num_threads=threads,
            sample_rate=sample_rate,
            provider="cpu",
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=2.4,
            rule2_min_trailing_silence=0.8,
            rule3_min_utterance_length=20.0,
        )
        return cls(recognizer, sample_rate=sample_rate)

    def create_session(self, sample_rate: int) -> ParaformerSession:
        if sample_rate != self.sample_rate:
            raise ValueError(f"ASR expects {self.sample_rate} Hz audio, got {sample_rate}")
        return ParaformerSession(self._recognizer, sample_rate)
