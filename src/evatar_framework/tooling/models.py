import argparse
from pathlib import Path

from .model_manifest import verify_runtime_lock, write_runtime_lock


def download_wake_model(name: str) -> None:
    try:
        from openwakeword.utils import download_models  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError("install the runtime extra before downloading wake models") from exc
    download_models([name])


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare local EvatarFramework model assets")
    commands = parser.add_subparsers(dest="command", required=True)
    wake = commands.add_parser("download-wake", help="download an official openWakeWord ONNX model")
    wake.add_argument("--name", default="hey_jarvis")
    lock = commands.add_parser("lock", help="hash prepared model artifacts")
    lock.add_argument("--model-dir", type=Path, default=Path("models"))
    lock.add_argument("--manifest", type=Path, default=Path("models/manifest.json"))
    lock.add_argument("--output", type=Path, default=Path("models/runtime-lock.json"))
    verify = commands.add_parser("verify", help="verify prepared model artifacts")
    verify.add_argument("--model-dir", type=Path, default=Path("models"))
    verify.add_argument("--lock", type=Path, default=Path("models/runtime-lock.json"))
    verify.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if args.command == "download-wake":
        download_wake_model(args.name)
    elif args.command == "lock":
        artifacts = write_runtime_lock(args.model_dir, args.manifest, args.output)
        print(f"locked {len(artifacts)} model artifacts in {args.output}")
    elif args.command == "verify":
        artifacts = verify_runtime_lock(args.model_dir, args.lock, args.manifest)
        print(f"verified {len(artifacts)} model artifacts")


if __name__ == "__main__":
    main()
