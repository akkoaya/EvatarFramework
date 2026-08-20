from typing import Literal

from ...core.config import Settings, WakeMode

ClientKind = Literal["browser", "native"]


def create_room_token(
    settings: Settings,
    *,
    identity: str,
    client: ClientKind,
    wake_mode: WakeMode,
    wake_word: str | None = None,
    room: str | None = None,
    extra_attributes: dict[str, str] | None = None,
) -> str:
    try:
        from livekit import api
    except ImportError as exc:
        raise RuntimeError("livekit-api is not installed") from exc

    grants = api.VideoGrants(
        room_join=True,
        room=room or settings.livekit_room,
        can_update_own_metadata=True,
    )
    attributes: dict[str, str] = {"wake_mode": wake_mode, "client": client}
    if wake_word is not None:
        attributes["wake_word"] = wake_word
    if extra_attributes:
        attributes.update(extra_attributes)
    return (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_attributes(attributes)
        .with_grants(grants)
        .to_jwt()
    )
