from pathlib import Path

from evatar_framework.benchmark.fixtures import (
    default_fixtures,
    load_fixtures,
    transcript_matches,
    validate_asr_wav,
    write_fixtures,
    write_sine_fixture,
)


def test_fixture_manifest_round_trip(tmp_path: Path) -> None:
    manifest = default_fixtures(tmp_path)
    path = write_fixtures(tmp_path, manifest)
    loaded = load_fixtures(tmp_path)
    assert path.is_file()
    assert loaded.asr[0].name == "zh_hello"
    assert loaded.llm_prompts == manifest.llm_prompts
    assert loaded.tts_sentences == manifest.tts_sentences


def test_sine_fixture_validates_as_16khz_mono_pcm(tmp_path: Path) -> None:
    path = tmp_path / "asr.wav"
    write_sine_fixture(path)
    assert validate_asr_wav(path) == 2000


def test_transcript_matches_normalizes_whitespace() -> None:
    assert transcript_matches("你 好，Evatar", "你好")
    assert not transcript_matches("再见", "你好")
    assert transcript_matches("anything", "")
