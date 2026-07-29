from typing import Literal

from ...core.config import Settings, WakeMode

ClientKind = Literal["browser", "native"]


def create_room_token(
    settings: Settings,
    *,
    identity: str,
    client: ClientKind,
    wake_mode: WakeMode,
) -> str:
    try:
        from livekit import api
    except ImportError as exc:
        raise RuntimeError("livekit-api is not installed") from exc

    grants = api.VideoGrants(
        room_join=True,
        room=settings.livekit_room,
        can_update_own_metadata=True,
    )
    return (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_attributes({"wake_mode": wake_mode, "client": client})
        .with_grants(grants)
        .to_jwt()
    )
