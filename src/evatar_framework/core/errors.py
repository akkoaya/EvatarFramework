class FrameworkError(Exception):
    """Base error with a stable machine-readable code."""

    code = "framework_error"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


class ConfigurationError(FrameworkError):
    code = "configuration_error"


class DependencyUnavailable(FrameworkError):
    code = "dependency_unavailable"


class PersistenceError(FrameworkError):
    code = "persistence_error"


class AudioContractError(FrameworkError):
    code = "audio_contract_error"


class EventContractError(FrameworkError):
    code = "event_contract_error"
