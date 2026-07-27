class EvatarError(Exception):
    """Base error with a stable machine-readable code."""

    code = "evatar_error"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


class ConfigurationError(EvatarError):
    code = "configuration_error"


class DependencyUnavailable(EvatarError):
    code = "dependency_unavailable"


class PersistenceError(EvatarError):
    code = "persistence_error"


class AudioContractError(EvatarError):
    code = "audio_contract_error"
