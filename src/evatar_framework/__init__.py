"""Stable public contracts for EvatarFramework."""

from .core.audio import AudioFrame, AudioSource
from .core.config import Settings
from .core.errors import (
    AudioContractError,
    ConfigurationError,
    DependencyUnavailable,
    EventContractError,
    FrameworkError,
    PersistenceError,
)
from .core.events import (
    DEFAULT_SESSION_EVENT_TOPIC,
    SESSION_EVENT_SCHEMA_VERSION,
    AgentSessionEventProjector,
    EventKind,
    SessionEvent,
    decode_session_event,
    encode_session_event,
)

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_SESSION_EVENT_TOPIC",
    "SESSION_EVENT_SCHEMA_VERSION",
    "AgentSessionEventProjector",
    "AudioContractError",
    "AudioFrame",
    "AudioSource",
    "ConfigurationError",
    "DependencyUnavailable",
    "EventContractError",
    "EventKind",
    "FrameworkError",
    "PersistenceError",
    "SessionEvent",
    "Settings",
    "__version__",
    "decode_session_event",
    "encode_session_event",
]
