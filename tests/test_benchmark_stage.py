import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from evatar_framework.benchmark.fixtures import AsrFixture, FixtureManifest, write_sine_fixture
from evatar_framework.benchmark.runners.stage import run_stage_benchmark
from evatar_framework.core.config import Settings
from evatar_framework.providers.contracts import Capability
from evatar_framework.providers.secrets import AESGCMSecretStore
from evatar_framework.providers.service import ProviderService
from evatar_framework.providers.store import ProviderStore


class FakeStream:
    def __init__(self, events: list[Any]) -> None:
        self._events = events

    def push_frame(self, frame: Any) -> None:
        pass

    def end_input(self) -> None:
        pass

    def __aiter__(self) -> Any:
        return self._iterate()

    async def _iterate(self) -> Any:
        for event in self._events:
            yield event

    async def aclose(self) -> None:
        pass


class FakeSTT:
    def stream(self) -> FakeStream:
        return FakeStream(
            [
                SimpleNamespace(
                    type="interim_transcript",
                    alternatives=[SimpleNamespace(text="你好")],
                ),
                SimpleNamespace(
                    type="final_transcript",
                    alternatives=[SimpleNamespace(text="你好")],
                ),
            ]
        )


class FakeLLM:
    async def chat(self, chat_ctx: Any, instructions: str = "") -> Any:
        for token in ("你好，", "我是本地助手。"):
            yield token


class FakeTTS:
    async def synthesize(self, text: str) -> Any:
        yield SimpleNamespace(frame=SimpleNamespace(data=bytes(320)))


def _service(tmp_path: Path) -> ProviderService:
    return ProviderService(
        ProviderStore(tmp_path / "providers.sqlite3"), AESGCMSecretStore(bytes(32))
    )


def _factory(_service: ProviderService, capability: Capability, _tuning: Any) -> Any:
    if capability is Capability.ASR:
        return FakeSTT()
    if capability is Capability.LLM:
        return FakeLLM()
    return FakeTTS()


def test_stage_benchmark_with_fake_adapters(tmp_path: Path) -> None:
    wav = tmp_path / "zh.wav"
    write_sine_fixture(wav)
    manifest = FixtureManifest(
        asr=(AsrFixture("zh", str(wav), "你好"),),
        llm_prompts=("用一句话介绍你自己。",),
        tts_sentences=("你好，我是本地语音助手。",),
    )
    run, samples = asyncio.run(
        run_stage_benchmark(
            Settings(data_dir=tmp_path),
            _service(tmp_path),
            manifest,
            repeat=2,
            adapter_factory=_factory,
        )
    )
    assert run.status == "completed"
    assert run.track == "stage"
    assert {stage for stage in run.stages} == {"asr", "llm", "tts"}
    assert all(summary.ok == summary.count for summary in run.stages.values())
    assert all(sample.first_response_ms is not None for sample in samples)
    assert (tmp_path / "benchmark" / "runs" / run.samples_path).is_file()
    assert (tmp_path / "benchmark" / "runs" / run.run_id / "run.json").is_file()


def test_stage_benchmark_reports_missing_fixture(tmp_path: Path) -> None:
    manifest = FixtureManifest(
        asr=(AsrFixture("missing", str(tmp_path / "missing.wav"), "你好"),),
        llm_prompts=(),
        tts_sentences=(),
    )
    run, samples = asyncio.run(
        run_stage_benchmark(
            Settings(data_dir=tmp_path),
            _service(tmp_path),
            manifest,
            repeat=1,
            capabilities=("asr",),
            adapter_factory=_factory,
        )
    )
    assert run.status == "failed"
    assert samples[0].ok is False
    assert "fixture missing" in (samples[0].error or "")
