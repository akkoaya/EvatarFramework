# mypy: disable-error-code="import-not-found,no-untyped-def,untyped-decorator"
import asyncio
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from uuid import uuid4

from ..core.config import Settings, WakeMode
from ..integrations.livekit.tokens import create_room_token
from ..providers.memory.store import MemoryStore, UserProfile
from ..providers.speaker.store import EcapaTDNNProvider, RegistrationSession, SpeakerStore
from .benchmark_api import create_benchmark_router
from .provider_api import _pcm_from_upload, create_provider_router, create_provider_service
from .voice_health import collect_voice_health


def create_app(settings: Settings | None = None):
    """Create the optional localhost API without importing FastAPI in core workers."""
    try:
        from fastapi import FastAPI, File, HTTPException, UploadFile
        from fastapi.responses import FileResponse
        from fastapi.staticfiles import StaticFiles
        from pydantic import BaseModel, Field
        from starlette.middleware.cors import CORSMiddleware
    except ImportError as exc:
        raise RuntimeError("fastapi is required for the localhost web API") from exc

    config = settings or Settings()
    config.ensure_data_dir()
    memory = MemoryStore(config.data_dir / "memory.sqlite3")
    speakers = SpeakerStore(config.data_dir / "speakers", config.speaker_embedding_dim)
    voiceprint_provider = EcapaTDNNProvider()
    registrations: dict[str, RegistrationSession] = {}
    registration_lock = Lock()
    app = FastAPI(title="EvatarFramework Reference API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:3000",
            "http://localhost:3000",
            "http://127.0.0.1:3001",
            "http://localhost:3001",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"] ,
    )
    app.include_router(create_provider_router(config))
    app.include_router(create_benchmark_router(config))
    provider_service = create_provider_service(config)

    class ProfileRequest(BaseModel):
        user_id: str = Field(min_length=1, max_length=128)
        display_name: str = Field(min_length=1, max_length=128)
        preferences: dict[str, object] = Field(default_factory=dict)

    class TokenRequest(BaseModel):
        identity: str = Field(min_length=1, max_length=128)
        wake_mode: WakeMode
        wake_word: str | None = Field(default=None, min_length=1, max_length=260)
        voiceprint: bool = False

    class RegistrationRequest(BaseModel):
        user_id: str = Field(min_length=1, max_length=128)

    class EmbeddingRequest(BaseModel):
        embedding: list[float]

    web_root = Path(__file__).resolve().parents[3] / "examples" / "browser-voice-client"
    dist_root = config.web_dist_dir
    if (dist_root / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist_root / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        built = dist_root / "index.html"
        return FileResponse(built if built.exists() else web_root / "index.html")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "evatar-framework"}

    @app.get("/api/voice/health")
    async def voice_health() -> dict[str, object]:
        return await collect_voice_health(config, provider_service)

    @app.get("/api/config")
    def public_config() -> dict[str, object]:
        return {
            "wake_mode": config.wake_mode,
            "wake_word": config.wake_word,
            "session_event_topic": config.session_event_topic,
            "session_control_topic": config.session_control_topic,
            "memory_enabled": config.memory_enabled,
        }

    @app.post("/api/token")
    def create_token(request: TokenRequest) -> dict[str, str]:
        room = f"{config.livekit_room}-{uuid4().hex}"
        attributes: dict[str, str] = {}
        if request.voiceprint:
            attributes["voiceprint"] = "1"
        try:
            token = create_room_token(
                config,
                identity=request.identity,
                client="browser",
                wake_mode=request.wake_mode,
                wake_word=(
                    None
                    if request.wake_mode == "disabled"
                    else (request.wake_word or config.wake_word).strip()
                ),
                room=room,
                extra_attributes=attributes,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="livekit-api is not installed") from exc
        return {
            "token": token,
            "url": config.livekit_public_url,
            "room": room,
            "session_event_topic": config.session_event_topic,
            "session_control_topic": config.session_control_topic,
        }

    @app.put("/api/users")
    def upsert_user(request: ProfileRequest) -> dict[str, object]:
        profile = UserProfile(request.user_id, request.display_name, request.preferences)
        memory.upsert_user(profile)
        return asdict(profile)

    @app.get("/api/users/{user_id}")
    def get_user(user_id: str) -> dict[str, object]:
        profile = memory.get_user(user_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="user not found")
        return asdict(profile)

    @app.delete("/api/users/{user_id}")
    def delete_user(user_id: str) -> dict[str, bool]:
        memory.delete_user(user_id)
        speakers.delete(user_id)
        return {"deleted": True}

    @app.post("/api/registrations")
    def start_registration(request: RegistrationRequest) -> dict[str, object]:
        with registration_lock:
            registrations[request.user_id] = RegistrationSession(request.user_id, config.registration_utterances)
        return {"user_id": request.user_id, "required": config.registration_utterances, "collected": 0}

    @app.post("/api/registrations/{user_id}/embeddings")
    def add_embedding(user_id: str, request: EmbeddingRequest) -> dict[str, object]:
        with registration_lock:
            registration = registrations.get(user_id)
            if registration is None:
                raise HTTPException(status_code=404, detail="registration not found")
            collected = registration.add(request.embedding)
            return {"user_id": user_id, "collected": collected, "complete": registration.complete}

    @app.post("/api/registrations/{user_id}/utterances")
    async def add_utterance(user_id: str, audio: UploadFile = File(...)) -> dict[str, object]:  # noqa: B008
        with registration_lock:
            registration = registrations.get(user_id)
            if registration is None:
                raise HTTPException(status_code=404, detail="registration not found")
        try:
            payload = await audio.read(config.provider_max_response_bytes + 1)
            if not payload or len(payload) > config.provider_max_response_bytes:
                raise HTTPException(status_code=422, detail="audio is empty or exceeds the size limit")
            pcm = _pcm_from_upload(payload, sample_rate=16000)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"invalid audio: {exc}") from exc
        try:
            embedding = await asyncio.to_thread(voiceprint_provider.embed, pcm, 16000)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"voiceprint embedding failed: {exc}") from exc
        with registration_lock:
            registration = registrations.get(user_id)
            if registration is None:
                raise HTTPException(status_code=404, detail="registration not found")
            try:
                collected = registration.add(embedding.tolist())
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"user_id": user_id, "collected": collected, "complete": registration.complete}

    @app.post("/api/registrations/{user_id}/complete")
    def complete_registration(user_id: str) -> dict[str, bool]:
        with registration_lock:
            registration = registrations.get(user_id)
            if registration is None:
                raise HTTPException(status_code=404, detail="registration not found")
            try:
                registration.commit(speakers)
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            registrations.pop(user_id, None)
        return {"registered": True}

    @app.delete("/api/registrations/{user_id}")
    def cancel_registration(user_id: str) -> dict[str, bool]:
        with registration_lock:
            cancelled = registrations.pop(user_id, None) is not None
        return {"cancelled": cancelled}

    @app.get("/{route:path}", include_in_schema=False)
    def console_route(route: str):
        """Serve the React entry point for client-side console routes."""
        if route.startswith("api/"):
            raise HTTPException(status_code=404, detail="not found")
        built = dist_root / "index.html"
        return FileResponse(built if built.exists() else web_root / "index.html")

    return app
