from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from ..providers.asr.paraformer_engine import ParaformerEngine, ParaformerResult
from ..providers.asr.protocol import ASR_PROTOCOL_VERSION

logger = logging.getLogger(__name__)


def _event(result: ParaformerResult) -> dict[str, object]:
    return {
        "version": ASR_PROTOCOL_VERSION,
        "type": "final" if result.final else "partial",
        "request_id": result.request_id,
        "text": result.text,
    }


def create_app(engine: ParaformerEngine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = engine or await asyncio.to_thread(ParaformerEngine.from_environment)
        yield

    app = FastAPI(title="EvatarFramework Streaming Paraformer", lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict[str, object]:
        loaded = getattr(app.state, "engine", None)
        return {"status": "ready" if loaded else "loading", "provider": "cpu"}

    @app.websocket("/v1/audio/transcriptions/stream")
    async def stream(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            hello = await websocket.receive_text()
            value = json.loads(hello)
            if value.get("version") != ASR_PROTOCOL_VERSION or value.get("command") != "start":
                await websocket.close(code=1002, reason="protocol mismatch")
                return
            sample_rate = value.get("sample_rate")
            if isinstance(sample_rate, bool) or not isinstance(sample_rate, int):
                await websocket.close(code=1003, reason="invalid sample rate")
                return
            session = cast(ParaformerEngine, app.state.engine).create_session(sample_rate)
            await websocket.send_json({
                "version": ASR_PROTOCOL_VERSION,
                "type": "ready",
                "request_id": session.request_id,
                "text": "",
            })
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if payload := message.get("bytes"):
                    results = await asyncio.to_thread(session.accept_pcm16, payload)
                elif text := message.get("text"):
                    command = json.loads(text)
                    if command.get("version") != ASR_PROTOCOL_VERSION:
                        await websocket.close(code=1002, reason="protocol mismatch")
                        return
                    if command.get("command") == "flush":
                        results = await asyncio.to_thread(session.flush)
                    elif command.get("command") == "end":
                        results = await asyncio.to_thread(session.flush)
                        for result in results:
                            await websocket.send_json(_event(result))
                        await websocket.close()
                        return
                    else:
                        await websocket.close(code=1003, reason="unknown command")
                        return
                else:
                    continue
                for result in results:
                    await websocket.send_json(_event(result))
        except (WebSocketDisconnect, asyncio.CancelledError):
            return
        except Exception as exc:
            logger.exception("streaming ASR session failed")
            try:
                await websocket.send_json({
                    "version": ASR_PROTOCOL_VERSION,
                    "type": "error",
                    "request_id": "",
                    "message": str(exc),
                })
                await websocket.close(code=1011)
            except RuntimeError:
                pass

    return app


app = create_app()
