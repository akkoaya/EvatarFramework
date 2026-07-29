import hashlib
import json
import sys
import urllib.request
from io import BytesIO
from pathlib import Path
from types import ModuleType
from typing import Self

import pytest

from evatar_framework.core.errors import ConfigurationError
from evatar_framework.tooling import prepare_models
from evatar_framework.tooling.model_manifest import (
    ModelSource,
    load_model_sources,
    verify_runtime_lock,
    write_runtime_lock,
)


class _DownloadResponse(BytesIO):
    def __init__(self, payload: bytes, *, status: int) -> None:
        super().__init__(payload)
        self.status = status

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def test_prepare_models_cli_defaults_to_repository_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received: list[tuple[Path, Path, set[str]]] = []
    monkeypatch.setattr(
        prepare_models,
        "prepare",
        lambda model_dir, manifest, components: received.append((model_dir, manifest, components)),
    )
    monkeypatch.setattr(sys, "argv", ["prepare_models"])

    prepare_models.main()

    assert received == [(Path("models"), Path("models/manifest.json"), {"asr", "llm", "tts"})]


def test_download_reports_progress(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = b"model-data"
    monkeypatch.setattr(
        prepare_models.urllib.request,
        "urlopen",
        lambda _request, timeout: _DownloadResponse(payload, status=200),
    )

    destination = tmp_path / "model.bin"
    prepare_models._download(
        "https://example.invalid/model.bin",
        destination,
        expected_size=len(payload),
        label="Test model",
    )

    assert destination.read_bytes() == payload
    progress = capsys.readouterr().err
    assert "Test model:" in progress
    assert "100.0%" in progress


def test_download_resumes_partial_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    destination = tmp_path / "model.bin"
    partial = tmp_path / "model.bin.part"
    partial.write_bytes(b"model-")
    requests: list[urllib.request.Request] = []

    def open_range(request: urllib.request.Request, timeout: int) -> _DownloadResponse:
        requests.append(request)
        return _DownloadResponse(b"data", status=206)

    monkeypatch.setattr(prepare_models.urllib.request, "urlopen", open_range)

    prepare_models._download("https://example.invalid/model.bin", destination, expected_size=10)

    assert destination.read_bytes() == b"model-data"
    assert requests[0].get_header("Range") == "bytes=6-"


def test_download_retries_after_a_truncated_response(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    responses = iter(
        [_DownloadResponse(b"model-", status=200), _DownloadResponse(b"model-data", status=200)]
    )
    monkeypatch.setattr(
        prepare_models.urllib.request,
        "urlopen",
        lambda _request, timeout: next(responses),
    )

    destination = tmp_path / "model.bin"
    prepare_models._download("https://example.invalid/model.bin", destination, expected_size=10)

    assert destination.read_bytes() == b"model-data"


def test_cosyvoice_uses_its_modelscope_revision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = load_model_sources(Path("models/manifest.json"))["tts"]
    received: dict[str, object] = {}
    modelscope = ModuleType("modelscope")
    hub = ModuleType("modelscope.hub")
    file_download = ModuleType("modelscope.hub.file_download")

    def download(
        model_id: str, file_path: str, *, revision: str, cache_dir: str, local_dir: str
    ) -> str:
        received.update(
            model_id=model_id,
            revision=revision,
            cache_dir=cache_dir,
            local_dir=local_dir,
        )
        artifact = Path(local_dir) / file_path
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"model")
        return str(artifact)

    file_download.model_file_download = download  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "modelscope", modelscope)
    monkeypatch.setitem(sys.modules, "modelscope.hub", hub)
    monkeypatch.setitem(sys.modules, "modelscope.hub.file_download", file_download)

    prepare_models._prepare_tts(source, tmp_path)

    assert received["model_id"] == "iic/CosyVoice2-0.5B"
    assert received["revision"] == "master"
    assert received["cache_dir"] == str(tmp_path / "_modelscope-cache")


def test_repository_manifest_pins_full_engine_revisions() -> None:
    sources = load_model_sources(Path("models/manifest.json"))
    assert set(sources) == {"asr", "llm", "tts"}
    assert all(len(source.engine_revision) == 40 for source in sources.values())
    assert sources["asr"].metadata["model"] == "sherpa-onnx-streaming-paraformer-bilingual-zh-en"
    assert sources["llm"].metadata["quantization"] == "AutoRound W4A16"


def test_prepare_llm_downloads_and_verifies_pinned_artifacts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payload = b"model"
    source = ModelSource(
        name="llm",
        engine="vLLM",
        engine_revision="a" * 40,
        target=Path("qwen"),
        required_files=(Path("model.safetensors"),),
        metadata={
            "repository": "example/qwen",
            "revision": "b" * 40,
            "artifacts": [
                {
                    "path": "model.safetensors",
                    "size": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }
            ],
        },
    )
    downloaded: list[tuple[str, Path, int | None]] = []

    def download(url: str, target: Path, *, expected_size: int | None, label: str | None) -> None:
        downloaded.append((url, target, expected_size))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)

    monkeypatch.setattr(prepare_models, "_download", download)
    monkeypatch.setenv("EVATAR_FRAMEWORK_HF_ENDPOINT", "https://models.example")

    prepare_models._prepare_llm(source, tmp_path)

    assert downloaded == [
        (
            f"https://models.example/example/qwen/resolve/{'b' * 40}/model.safetensors",
            tmp_path / "qwen" / "model.safetensors",
            len(payload),
        )
    ]


def test_prepare_llm_rejects_an_invalid_pinned_artifact_hash(tmp_path: Path) -> None:
    source = ModelSource(
        name="llm",
        engine="vLLM",
        engine_revision="a" * 40,
        target=Path("qwen"),
        required_files=(Path("model.safetensors"),),
        metadata={
            "repository": "example/qwen",
            "revision": "b" * 40,
            "artifacts": [{"path": "model.safetensors", "size": 1, "sha256": "invalid"}],
        },
    )

    with pytest.raises(ConfigurationError, match="artifact metadata"):
        prepare_models._prepare_llm(source, tmp_path)


def test_runtime_lock_round_trip_and_detects_tampering(tmp_path: Path) -> None:
    model_dir = tmp_path / "models"
    artifact = model_dir / "engine" / "model.bin"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"model")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "models": {
                    "test": {
                        "engine": "test",
                        "engine_revision": "a" * 40,
                        "target": "engine",
                        "required_files": ["model.bin"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    lock = tmp_path / "runtime-lock.json"

    write_runtime_lock(model_dir, manifest, lock)
    assert verify_runtime_lock(model_dir, lock, manifest)[0].path == Path("engine/model.bin")

    artifact.write_bytes(b"changed")
    with pytest.raises(ConfigurationError, match="size mismatch"):
        verify_runtime_lock(model_dir, lock, manifest)


def test_runtime_lock_rejects_parent_path(tmp_path: Path) -> None:
    lock = tmp_path / "runtime-lock.json"
    lock.write_text(
        json.dumps(
            {
                "version": 1,
                "artifacts": [{"path": "../secret", "sha256": "0" * 64, "size": 1}],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError, match="escapes"):
        verify_runtime_lock(tmp_path, lock)


def test_runtime_lock_rejects_empty_or_different_manifest(tmp_path: Path) -> None:
    lock = tmp_path / "runtime-lock.json"
    lock.write_text(json.dumps({"version": 1, "artifacts": []}), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="no artifacts"):
        verify_runtime_lock(tmp_path, lock)

    model_dir = tmp_path / "models"
    artifact = model_dir / "engine" / "model.bin"
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes(b"model")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "version": 1,
                "models": {
                    "test": {
                        "engine": "test",
                        "engine_revision": "a" * 40,
                        "target": "engine",
                        "required_files": ["model.bin"],
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    write_runtime_lock(model_dir, manifest, lock)
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace('"test"', '"changed"'), encoding="utf-8"
    )
    with pytest.raises(ConfigurationError, match="does not match"):
        verify_runtime_lock(model_dir, lock, manifest)
