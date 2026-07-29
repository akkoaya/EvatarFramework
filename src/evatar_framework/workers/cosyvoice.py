from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..core.errors import ConfigurationError, DependencyUnavailable


class SpeechRequest(BaseModel):
    model: str
    input: str = Field(min_length=1, max_length=8000)
    voice: str
    response_format: str = "pcm"
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class SpeechEngine(Protocol):
    sample_rate: int
    voice_id: str

    def synthesize(self, text: str, speed: float) -> Iterator[bytes]: ...


class CosyVoiceEngine:
    def __init__(self, model: Any, *, voice_id: str, mode: str) -> None:
        self._model = model
        self.voice_id = voice_id
        self._mode = mode
        self.sample_rate = int(model.sample_rate)

    @classmethod
    def from_environment(cls) -> CosyVoiceEngine:
        try:
            from cosyvoice.cli.cosyvoice import CosyVoice2  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DependencyUnavailable("CosyVoice2 runtime is required by the TTS worker") from exc

        model_dir = Path(
            os.getenv("EVATAR_FRAMEWORK_TTS_MODEL_DIR", "/models/cosyvoice2-0.5b")
        )
        if not (model_dir / "cosyvoice2.yaml").is_file():
            raise ConfigurationError(f"CosyVoice2 model is missing: {model_dir}")
        voice_id = os.getenv("EVATAR_FRAMEWORK_TTS_VOICE", "fixed")
        model = CosyVoice2(str(model_dir), load_jit=False, load_trt=False, fp16=True)
        if voice_id in model.list_available_spks():
            return cls(model, voice_id=voice_id, mode="sft")

        prompt_wav = Path(
            os.getenv("EVATAR_FRAMEWORK_TTS_PROMPT_WAV", "/models/voice/prompt.wav")
        )
        prompt_text = os.getenv("EVATAR_FRAMEWORK_TTS_PROMPT_TEXT", "")
        if not prompt_text or not prompt_wav.is_file():
            raise ConfigurationError(
                f"fixed voice {voice_id!r} is unavailable and prompt voice data is incomplete"
            )
        model.add_zero_shot_spk(prompt_text, str(prompt_wav), voice_id)
        return cls(model, voice_id=voice_id, mode="zero_shot")

    def synthesize(self, text: str, speed: float) -> Iterator[bytes]:
        if self._mode == "sft":
            outputs = self._model.inference_sft(
                text, self.voice_id, stream=True, speed=speed
            )
        else:
            outputs = self._model.inference_zero_shot(
                text, "", "", zero_shot_spk_id=self.voice_id, stream=True, speed=speed
            )
        for output in outputs:
            tensor = output["tts_speech"].detach().cpu().numpy().reshape(-1)
            pcm = np.clip(tensor, -1.0, 1.0)
            yield (pcm * 32767.0).astype("<i2").tobytes()


def create_app(engine: SpeechEngine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = engine or await asyncio.to_thread(CosyVoiceEngine.from_environment)
        yield

    app = FastAPI(title="EvatarFramework CosyVoice2", lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict[str, object]:
        loaded: SpeechEngine | None = getattr(app.state, "engine", None)
        if loaded is None:
            return {"status": "loading"}
        return {
            "status": "ready",
            "voice": loaded.voice_id,
            "sample_rate": loaded.sample_rate,
        }

    @app.post("/v1/audio/speech")
    async def speech(request: SpeechRequest) -> StreamingResponse:
        loaded: SpeechEngine = app.state.engine
        if request.model != "cosyvoice2-fixed" or request.voice != loaded.voice_id:
            raise HTTPException(status_code=400, detail="only the configured fixed voice is available")
        if request.response_format != "pcm":
            raise HTTPException(status_code=400, detail="response_format must be pcm")
        return StreamingResponse(
            loaded.synthesize(request.input, request.speed),
            media_type=f"audio/pcm;rate={loaded.sample_rate};channels=1",
            headers={
                "X-Audio-Sample-Rate": str(loaded.sample_rate),
                "X-Voice-Id": loaded.voice_id,
            },
        )

    return app


app = create_app()
