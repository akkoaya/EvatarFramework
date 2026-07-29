from pathlib import Path

import pytest

from evatar_framework.core.audio import AudioFrame
from evatar_framework.core.config import Settings
from evatar_framework.core.errors import AudioContractError


def test_settings_nested_paths_and_defaults(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    assert settings.wake_mode == "continuous"
    assert settings.continuous_idle_timeout_seconds == 60
    assert settings.llm_reasoning_effort == "none"
    assert settings.session_event_topic == "evatar.framework.session.events"
    assert settings.web_dist_dir == Path("examples/browser-voice-client/dist")
    assert settings.ensure_data_dir().exists()


def test_audio_frame_is_exactly_10ms_pcm16() -> None:
    frame = AudioFrame.from_pcm(bytes(960), 0)
    assert frame.sample_rate == 48000


def test_audio_frame_rejects_wrong_size() -> None:
    with pytest.raises(AudioContractError):
        AudioFrame.from_pcm(bytes(100), 0)


def test_native_audio_requires_both_fixed_endpoint_ids() -> None:
    with pytest.raises(ValueError, match="capture and render endpoint IDs"):
        Settings(native_audio_enabled=True, native_capture_endpoint_id="capture-only")
    settings = Settings(
        native_audio_enabled=True,
        native_capture_endpoint_id="{capture-guid}",
        native_render_endpoint_id="{render-guid}",
    )
    assert settings.native_capture_endpoint_id == "{capture-guid}"


def test_native_audio_queue_and_reconnect_ranges_are_coherent() -> None:
    with pytest.raises(ValueError, match="prebuffer"):
        Settings(native_queue_frames=3, native_render_prebuffer_frames=4)
    with pytest.raises(ValueError, match="initial delay"):
        Settings(native_reconnect_initial_seconds=2, native_reconnect_max_seconds=1)
    settings = Settings(native_pipe_prefix="evatar.framework.test")
    assert settings.native_control_pipe == r"\\.\pipe\evatar.framework.test.control"


def test_settings_use_framework_environment_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVATAR_FRAMEWORK_SESSION_EVENT_TOPIC", "consumer.events")
    assert Settings().session_event_topic == "consumer.events"
