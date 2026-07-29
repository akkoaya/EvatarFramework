from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core.errors import ConfigurationError


@dataclass(frozen=True)
class ModelSource:
    name: str
    engine: str
    engine_revision: str
    target: Path
    required_files: tuple[Path, ...]
    metadata: dict[str, object]


@dataclass(frozen=True)
class RuntimeArtifact:
    path: Path
    sha256: str
    size: int


def _load_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigurationError(f"cannot read model manifest: {path}") from exc
    if not isinstance(value, dict):
        raise ConfigurationError(f"model manifest must be a JSON object: {path}")
    return value


def load_model_sources(path: Path) -> dict[str, ModelSource]:
    document = _load_object(path)
    if document.get("version") != 1 or not isinstance(document.get("models"), dict):
        raise ConfigurationError("unsupported model manifest version")
    sources: dict[str, ModelSource] = {}
    for name, untyped in document["models"].items():
        if not isinstance(name, str) or not isinstance(untyped, dict):
            raise ConfigurationError("invalid model manifest entry")
        engine = untyped.get("engine")
        revision = untyped.get("engine_revision")
        target = untyped.get("target")
        required = untyped.get("required_files", [])
        if not isinstance(engine, str) or not engine:
            raise ConfigurationError(f"model {name} is missing an immutable engine/target")
        if not isinstance(revision, str) or not revision:
            raise ConfigurationError(f"model {name} is missing an immutable engine/target")
        if not isinstance(target, str) or not target:
            raise ConfigurationError(f"model {name} is missing an immutable engine/target")
        target_path = Path(target)
        if target_path.is_absolute() or ".." in target_path.parts:
            raise ConfigurationError(f"model {name} target escapes model directory")
        if len(revision) != 40 or any(char not in "0123456789abcdef" for char in revision):
            raise ConfigurationError(f"model {name} engine revision must be a full git SHA")
        if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
            raise ConfigurationError(f"model {name} required_files must be strings")
        required_paths = tuple(Path(item) for item in required)
        if any(item.is_absolute() or ".." in item.parts for item in required_paths):
            raise ConfigurationError(f"model {name} required_files escape model directory")
        metadata = {key: value for key, value in untyped.items() if key not in {
            "engine", "engine_revision", "target", "required_files"
        }}
        sources[name] = ModelSource(
            name=name,
            engine=engine,
            engine_revision=revision,
            target=target_path,
            required_files=required_paths,
            metadata=metadata,
        )
    return sources


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def write_runtime_lock(model_dir: Path, manifest_path: Path, output: Path) -> list[RuntimeArtifact]:
    sources = load_model_sources(manifest_path)
    artifacts: list[RuntimeArtifact] = []
    for source in sources.values():
        root = model_dir / source.target
        candidates = [root / item for item in source.required_files] if source.required_files else [root]
        for candidate in candidates:
            if not candidate.is_file():
                raise ConfigurationError(f"required model artifact is missing: {candidate}")
            artifacts.append(
                RuntimeArtifact(
                    path=candidate.relative_to(model_dir),
                    sha256=sha256_file(candidate),
                    size=candidate.stat().st_size,
                )
            )
    payload = {
        "version": 1,
        "manifest_sha256": sha256_file(manifest_path),
        "artifacts": [
            {"path": artifact.path.as_posix(), "sha256": artifact.sha256, "size": artifact.size}
            for artifact in artifacts
        ],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return artifacts


def verify_runtime_lock(
    model_dir: Path, lock_path: Path, manifest_path: Path | None = None
) -> list[RuntimeArtifact]:
    document = _load_object(lock_path)
    raw_artifacts = document.get("artifacts")
    if document.get("version") != 1 or not isinstance(raw_artifacts, list):
        raise ConfigurationError("unsupported runtime model lock version")
    if not raw_artifacts:
        raise ConfigurationError("runtime model lock contains no artifacts")
    if manifest_path is not None:
        expected_manifest_hash = document.get("manifest_sha256")
        if not isinstance(expected_manifest_hash, str) or expected_manifest_hash != sha256_file(manifest_path):
            raise ConfigurationError("runtime model lock does not match the configured manifest")
    verified: list[RuntimeArtifact] = []
    for item in raw_artifacts:
        if not isinstance(item, dict):
            raise ConfigurationError("invalid runtime model lock entry")
        raw_path, expected_hash, expected_size = item.get("path"), item.get("sha256"), item.get("size")
        if not isinstance(raw_path, str) or not isinstance(expected_hash, str) or not isinstance(expected_size, int):
            raise ConfigurationError("invalid runtime model lock fields")
        relative = Path(raw_path)
        if relative.is_absolute() or ".." in relative.parts:
            raise ConfigurationError(f"runtime model path escapes model directory: {raw_path}")
        artifact = model_dir / relative
        if not artifact.is_file() or artifact.stat().st_size != expected_size:
            raise ConfigurationError(f"model artifact size mismatch: {artifact}")
        if sha256_file(artifact) != expected_hash:
            raise ConfigurationError(f"model artifact checksum mismatch: {artifact}")
        verified.append(RuntimeArtifact(relative, expected_hash, expected_size))
    return verified
