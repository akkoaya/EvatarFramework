import argparse


def download_wake_model(name: str) -> None:
    try:
        from openwakeword.utils import download_models  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RuntimeError("install the runtime extra before downloading wake models") from exc
    download_models([name])


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare local Evatar model assets")
    commands = parser.add_subparsers(dest="command", required=True)
    wake = commands.add_parser("download-wake", help="download an official openWakeWord ONNX model")
    wake.add_argument("--name", default="hey_jarvis")
    args = parser.parse_args()
    if args.command == "download-wake":
        download_wake_model(args.name)


if __name__ == "__main__":
    main()
