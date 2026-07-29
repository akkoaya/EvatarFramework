from __future__ import annotations

import argparse
import base64
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Protocol, TextIO

from ..core.errors import ConfigurationError, DependencyUnavailable
from .model_manifest import ModelSource, load_model_sources, sha256_file, write_runtime_lock

_CHUNK_SIZE = 1024 * 1024
_PROGRESS_REFRESH_SECONDS = 0.25


def _format_bytes(value: float) -> str:
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024
    raise AssertionError("unreachable")


def _format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class _Progress:
    def __init__(
        self,
        label: str,
        *,
        total: int | None,
        initial: int = 0,
        stream: TextIO | None = None,
    ) -> None:
        self._label = label
        self._total = total
        self._initial = initial
        self._stream = stream or sys.stderr
        self._started_at = time.monotonic()
        self._last_rendered_at = 0.0
        self.update(initial, force=True)

    def update(self, current: int, *, force: bool = False, complete: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_rendered_at < _PROGRESS_REFRESH_SECONDS:
            return
        elapsed = max(now - self._started_at, 0.001)
        transferred = max(current - self._initial, 0)
        speed = transferred / elapsed
        parts = [f"{self._label}: {_format_bytes(current)}"]
        if self._total is not None:
            percentage = min(current / self._total * 100, 100.0) if self._total else 100.0
            parts[0] += f" / {_format_bytes(self._total)} ({percentage:5.1f}%)"
        if speed > 0:
            parts.append(f"{_format_bytes(speed)}/s")
            if self._total is not None and current < self._total:
                parts.append(f"ETA {_format_duration((self._total - current) / speed)}")
        print(" | ".join(parts), end="\n" if complete else "\r", file=self._stream, flush=True)
        self._last_rendered_at = now


class _ReadableBinary(Protocol):
    def read(self, size: int = -1) -> bytes: ...


class _WritableBinary(Protocol):
    def write(self, data: bytes) -> int: ...


def _copy_with_progress(
    response: _ReadableBinary,
    output: _WritableBinary,
    progress: _Progress,
    current_size: int,
) -> int:
    while chunk := response.read(_CHUNK_SIZE):
        output.write(chunk)
        current_size += len(chunk)
        progress.update(current_size)
    return current_size


def _download(
    url: str,
    destination: Path,
    *,
    expected_size: int | None = None,
    label: str | None = None,
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(destination.suffix + ".part")
    display_name = label or destination.name
    if (
        destination.exists()
        and expected_size is not None
        and destination.stat().st_size != expected_size
    ):
        if partial.exists():
            raise ConfigurationError(
                f"both partial and incomplete downloads exist for {destination}"
            )
        destination.replace(partial)
    for attempt in range(20):
        current_size = partial.stat().st_size if partial.exists() else 0
        initial_size = current_size
        if expected_size is not None and current_size == expected_size:
            _Progress(display_name, total=expected_size, initial=0).update(
                current_size, force=True, complete=True
            )
            break
        request = urllib.request.Request(url)
        mode = "wb"
        if current_size:
            request.add_header("Range", f"bytes={current_size}-")
            mode = "ab"
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if mode == "ab" and response.status != 206:
                    mode = "wb"
                    current_size = 0
                progress = _Progress(display_name, total=expected_size, initial=current_size)
                with partial.open(mode) as output:
                    current_size = _copy_with_progress(response, output, progress, current_size)
                progress.update(current_size, force=True, complete=True)
        except (OSError, TimeoutError) as exc:
            if attempt == 19:
                raise ConfigurationError(f"download failed after retries: {partial}") from exc
            retained = partial.stat().st_size if partial.exists() else 0
            print(
                f"{display_name}: connection interrupted at {_format_bytes(retained)}; "
                f"retrying with Range request ({attempt + 2}/20)",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(min(0.5 * (attempt + 1), 5.0))
            continue
        new_size = partial.stat().st_size
        if expected_size is None or new_size == expected_size:
            break
        if new_size <= initial_size:
            if attempt == 19:
                raise ConfigurationError(f"download made no progress after retries: {partial}")
            print(
                f"{display_name}: no bytes received at {_format_bytes(initial_size)}; "
                f"retrying with Range request ({attempt + 2}/20)",
                file=sys.stderr,
                flush=True,
            )
            time.sleep(min(0.5 * (attempt + 1), 5.0))
    if expected_size is not None and partial.stat().st_size != expected_size:
        raise ConfigurationError(
            f"download incomplete: {partial.stat().st_size} of {expected_size} bytes"
        )
    for attempt in range(5):
        try:
            partial.replace(destination)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.25 * (attempt + 1))


def _prepare_asr(source: ModelSource, model_dir: Path) -> None:
    url = source.metadata.get("source")
    expected_size = source.metadata.get("archive_size")
    expected_md5 = source.metadata.get("archive_md5_base64")
    if (
        not isinstance(url, str)
        or not isinstance(expected_size, int)
        or not isinstance(expected_md5, str)
    ):
        raise ConfigurationError("ASR manifest is missing archive integrity metadata")
    archive = model_dir / "_downloads" / Path(url).name
    if not archive.is_file() or archive.stat().st_size != expected_size:
        _download(url, archive, expected_size=expected_size, label=f"ASR {archive.name}")
    if archive.stat().st_size != expected_size:
        raise ConfigurationError(f"ASR archive size mismatch: {archive}")
    print(f"ASR: verifying archive checksum ({archive.name})", flush=True)
    digest_builder = hashlib.md5(usedforsecurity=False)
    with archive.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest_builder.update(chunk)
    digest = digest_builder.digest()
    if base64.b64encode(digest).decode("ascii") != expected_md5:
        raise ConfigurationError(f"ASR archive checksum mismatch: {archive}")

    target = model_dir / source.target
    target.mkdir(parents=True, exist_ok=True)
    print("ASR: extracting model files", flush=True)
    with tempfile.TemporaryDirectory(dir=model_dir) as temporary:
        with tarfile.open(archive, "r:bz2") as bundle:
            bundle.extractall(temporary, filter="data")
        extracted = Path(temporary)
        for relative in source.required_files:
            matches = list(extracted.rglob(relative.name))
            if len(matches) != 1:
                raise ConfigurationError(
                    f"ASR archive does not contain exactly one {relative.name}"
                )
            shutil.copy2(matches[0], target / relative)


def _prepare_llm(source: ModelSource, model_dir: Path) -> None:
    repository = source.metadata.get("repository")
    revision = source.metadata.get("revision")
    artifacts = source.metadata.get("artifacts")
    if (
        not isinstance(repository, str)
        or not isinstance(revision, str)
        or not isinstance(artifacts, list)
        or not artifacts
    ):
        raise ConfigurationError("LLM manifest is incomplete")
    target_dir = model_dir / source.target
    endpoint = os.getenv("EVATAR_FRAMEWORK_HF_ENDPOINT", "https://hf-mirror.com").rstrip("/")
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ConfigurationError("LLM artifact entry is invalid")
        name = artifact.get("path")
        expected_size = artifact.get("size")
        expected_hash = artifact.get("sha256")
        relative = Path(name) if isinstance(name, str) else None
        if (
            relative is None
            or relative.is_absolute()
            or ".." in relative.parts
            or not isinstance(expected_size, int)
            or expected_size <= 0
            or (
                expected_hash is not None
                and (
                    not isinstance(expected_hash, str)
                    or len(expected_hash) != 64
                    or any(character not in "0123456789abcdef" for character in expected_hash)
                )
            )
        ):
            raise ConfigurationError("LLM artifact metadata is invalid")
        target = target_dir / relative
        if not target.is_file() or target.stat().st_size != expected_size:
            url = f"{endpoint}/{repository}/resolve/{revision}/{relative.as_posix()}"
            _download(url, target, expected_size=expected_size, label=f"LLM {relative.name}")
        if isinstance(expected_hash, str) and sha256_file(target) != expected_hash:
            raise ConfigurationError(f"LLM artifact checksum mismatch: {target}")


def _modelscope_cache_dir(root: Path) -> Path:
    return (root / "_modelscope-cache").resolve()


def _prepare_tts(source: ModelSource, model_dir: Path) -> None:
    try:
        from modelscope.hub.file_download import model_file_download  # type: ignore[import-untyped]
    except ImportError as exc:
        raise DependencyUnavailable("install evatar-framework[models] to prepare CosyVoice2") from exc
    repository = source.metadata.get("repository")
    revision = source.metadata.get("revision")
    modelscope_revision = source.metadata.get("modelscope_revision", "master")
    if (
        not isinstance(repository, str)
        or not isinstance(revision, str)
        or not isinstance(modelscope_revision, str)
    ):
        raise ConfigurationError("TTS manifest is incomplete")
    target = model_dir / source.target
    target.mkdir(parents=True, exist_ok=True)
    cache_dir = _modelscope_cache_dir(model_dir)
    print(
        f"TTS: downloading ModelScope snapshot {repository}@{modelscope_revision} "
        "(per-file progress follows)",
        flush=True,
    )
    for relative in source.required_files:
        artifact = target / relative
        if not artifact.is_file():
            downloaded = model_file_download(
                model_id=repository,
                file_path=relative.as_posix(),
                revision=modelscope_revision,
                cache_dir=str(cache_dir),
                local_dir=str(target),
            )
            if downloaded is None or not Path(downloaded).is_file():
                raise ConfigurationError(
                    f"ModelScope did not return CosyVoice2 artifact: {relative}"
                )
        if not artifact.is_file():
            raise ConfigurationError(f"CosyVoice2 artifact is missing: {target / relative}")


def prepare(model_dir: Path, manifest: Path, components: set[str]) -> None:
    sources = load_model_sources(manifest)
    unknown = components - set(sources)
    if unknown:
        raise ConfigurationError(f"unknown model components: {sorted(unknown)}")
    model_dir = model_dir.resolve()
    model_dir.mkdir(parents=True, exist_ok=True)
    for component in ("asr", "llm", "tts"):
        if component not in components:
            continue
        source = sources[component]
        print(
            f"\n[{component.upper()}] Preparing {source.engine} in {model_dir / source.target}",
            flush=True,
        )
        {"asr": _prepare_asr, "llm": _prepare_llm, "tts": _prepare_tts}[component](
            source, model_dir
        )
        print(f"[{component.upper()}] Ready", flush=True)
    if components == set(sources):
        print("\nWriting runtime lock (checksumming prepared artifacts)", flush=True)
        write_runtime_lock(model_dir, manifest, model_dir / "runtime-lock.json")
        print(f"Runtime lock ready: {model_dir / 'runtime-lock.json'}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare immutable EvatarFramework model artifacts")
    parser.add_argument("--model-dir", type=Path, default=Path("models"))
    parser.add_argument("--manifest", type=Path, default=Path("models/manifest.json"))
    parser.add_argument(
        "--components",
        default="asr,llm,tts",
        help="comma-separated subset of asr,llm,tts",
    )
    args = parser.parse_args()
    prepare(args.model_dir, args.manifest, set(args.components.split(",")))


if __name__ == "__main__":
    main()
