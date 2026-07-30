from livekit import rtc

from evatar_framework.integrations.livekit.wake import WakeGateProcessor


def frame(value: int = 1) -> rtc.AudioFrame:
    return rtc.AudioFrame(bytes([value, 0]) * 1280, 16000, 1, 1280)


def test_gate_silences_until_wake_then_passes_audio() -> None:
    gate = WakeGateProcessor(lambda pcm: any(pcm), mode="continuous")
    source = frame()
    output = gate._process(source)
    assert gate.awake
    assert bytes(output.data) == bytes(source.data)


def test_each_turn_closes_gate() -> None:
    gate = WakeGateProcessor(lambda pcm: True, mode="wake_each_turn")
    gate._process(frame())
    gate.finish_turn()
    assert not gate.awake
    sleeping = gate._process(frame(0))
    assert not any(sleeping.data)


def test_continuous_gate_sleeps_only_when_agent_session_commands_it() -> None:
    wakes: list[None] = []
    gate = WakeGateProcessor(
        lambda pcm: any(pcm), mode="continuous", on_wake=lambda: wakes.append(None)
    )
    gate._process(frame())
    assert gate.awake
    assert len(wakes) == 1

    gate.sleep()
    assert not gate.awake
    assert not any(gate._process(frame(0)).data)


def test_disabled_gate_passes_audio_without_running_detector() -> None:
    calls: list[bytes] = []
    gate = WakeGateProcessor(lambda pcm: calls.append(pcm) is None, mode="disabled")
    source = frame()

    assert bytes(gate._process(source).data) == bytes(source.data)
    gate.sleep()
    assert gate.awake
    assert bytes(gate._process(source).data) == bytes(source.data)
    assert calls == []
