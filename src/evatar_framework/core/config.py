from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from .events import DEFAULT_SESSION_CONTROL_TOPIC, DEFAULT_SESSION_EVENT_TOPIC

WakeMode = Literal["disabled", "wake_each_turn", "continuous"]
WAKE_MODES = frozenset({"disabled", "wake_each_turn", "continuous"})
SpeakerMode = Literal["registered", "session"]


@dataclass(frozen=True, slots=True)
class TurnHandlingDefaults:
    """Versioned voice turn defaults shared by runtime and contract tests."""

    min_endpointing_delay: float = 0.3
    max_endpointing_delay: float = 2.0
    min_interruption_duration: float = 0.3
    false_interruption_timeout: float = 1.0
    endpointing_alpha: float = 0.9
    preemptive_generation: bool = True
    preemptive_tts: bool = False
    allow_interruptions: bool = True
    resume_false_interruption: bool = True
    # Local streaming STT has no aligned word timestamps, so VAD is authoritative.
    turn_detection: str = "vad"
    min_interruption_words: int = 0


DEFAULT_TURN_HANDLING = TurnHandlingDefaults()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EVATAR_FRAMEWORK_", env_nested_delimiter="__", extra="ignore"
    )

    app_name: str = "evatar-framework"
    environment: Literal["development", "test", "production"] = "development"
    data_dir: Path = Path("data")
    provider_database: Path | None = None
    provider_secret_key_file: Path | None = None
    provider_timeout_seconds: float = Field(default=15.0, gt=0, le=60)
    provider_max_response_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024)
    log_level: str = "INFO"
    log_json: bool = True

    livekit_url: str = "ws://127.0.0.1:7880"
    livekit_public_url: str = "ws://127.0.0.1:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "local-development-secret-change-me-32"
    livekit_room: str = "evatar-framework-local"
    session_event_topic: str = DEFAULT_SESSION_EVENT_TOPIC
    session_control_topic: str = DEFAULT_SESSION_CONTROL_TOPIC
    native_control_topic: str = "evatar.framework.audio.control"

    native_audio_enabled: bool = False
    native_capture_endpoint_id: str | None = None
    native_render_endpoint_id: str | None = None
    native_pipe_prefix: str = Field(
        default="evatar.framework.audio", pattern=r"^[A-Za-z0-9._-]+$"
    )
    native_capture_pipe: str = r"\\.\pipe\evatar.framework.audio.capture"
    native_render_pipe: str = r"\\.\pipe\evatar.framework.audio.render"
    native_control_pipe: str = r"\\.\pipe\evatar.framework.audio.control"
    native_agent_identity: str | None = None
    native_queue_frames: int = Field(default=20, ge=3, le=200)
    native_render_prebuffer_frames: int = Field(default=3, ge=1, le=20)
    native_reconnect_initial_seconds: float = Field(default=0.25, gt=0, le=5)
    native_reconnect_max_seconds: float = Field(default=5.0, ge=0.25, le=60)

    wake_mode: WakeMode = "continuous"
    wake_word: str = "Hi_Eva"
    continuous_idle_timeout_seconds: float = Field(default=60.0, ge=1, le=3600)
    wake_threshold: float = Field(default=0.5, ge=0, le=1)

    endpointing_min_delay: float = Field(
        default=DEFAULT_TURN_HANDLING.min_endpointing_delay, ge=0.05, le=10.0
    )
    endpointing_max_delay: float = Field(
        default=DEFAULT_TURN_HANDLING.max_endpointing_delay, ge=0.05, le=20.0
    )
    endpointing_alpha: float = Field(
        default=DEFAULT_TURN_HANDLING.endpointing_alpha, ge=0.0, le=1.0
    )
    interruption_min_duration: float = Field(
        default=DEFAULT_TURN_HANDLING.min_interruption_duration, ge=0.0, le=10.0
    )

    speaker_mode: SpeakerMode = "registered"
    speaker_match_threshold: float = Field(default=0.65, ge=-1, le=1)
    speaker_embedding_dim: int = Field(default=192, ge=1)
    registration_utterances: int = Field(default=3, ge=2, le=10)

    memory_enabled: bool = False
    asr_sample_rate: int = Field(default=16000, ge=8000, le=48000)
    web_dist_dir: Path = Path("examples/browser-voice-client/dist")

    @field_validator(
        "data_dir", "provider_database", "provider_secret_key_file", "web_dist_dir",
        mode="after"
    )
    @classmethod
    def expand_paths(cls, value: Path | None) -> Path | None:
        return value.expanduser() if value is not None else None

    def ensure_data_dir(self) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir

    def provider_database_path(self) -> Path:
        return self.provider_database or self.data_dir / "providers.sqlite3"

    def provider_secret_key_path(self) -> Path:
        return self.provider_secret_key_file or self.data_dir / "secrets" / "master.key"

    @model_validator(mode="after")
    def validate_native_audio(self) -> "Settings":
        if self.endpointing_min_delay > self.endpointing_max_delay:
            raise ValueError("endpointing min delay cannot exceed max delay")
        if "native_capture_pipe" not in self.model_fields_set:
            self.native_capture_pipe = rf"\\.\pipe\{self.native_pipe_prefix}.capture"
        if "native_render_pipe" not in self.model_fields_set:
            self.native_render_pipe = rf"\\.\pipe\{self.native_pipe_prefix}.render"
        if "native_control_pipe" not in self.model_fields_set:
            self.native_control_pipe = rf"\\.\pipe\{self.native_pipe_prefix}.control"
        configured = bool(self.native_capture_endpoint_id and self.native_render_endpoint_id)
        if self.native_audio_enabled and not configured:
            raise ValueError("native audio requires immutable capture and render endpoint IDs")
        if self.native_render_prebuffer_frames > self.native_queue_frames:
            raise ValueError("native render prebuffer cannot exceed queue capacity")
        if self.native_reconnect_initial_seconds > self.native_reconnect_max_seconds:
            raise ValueError("native reconnect initial delay cannot exceed its maximum")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
