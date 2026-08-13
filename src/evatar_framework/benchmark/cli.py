"""Command-line interface for the EvatarFramework benchmark harness."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..core.config import Settings
from ..providers.contracts import ProviderContractError
from ..runtime.provider_api import create_provider_service
from .budgets import (
    budget_from_run,
    budget_passed,
    compare_budget,
    default_budget,
    load_budget,
    write_budget,
)
from .fixtures import (
    default_fixtures,
    load_fixtures,
    synth_asr_fixtures,
    write_fixtures,
    write_sine_fixture,
)
from .report import (
    list_runs,
    load_run_document,
    validate_run_id,
)
from .runners.session import run_session_benchmark
from .runners.stage import StageCapability, run_stage_benchmark
from .tuning import TuningProfile, load_tuning, render_guide


def _settings(data_dir: Path | None) -> Settings:
    return Settings() if data_dir is None else Settings(data_dir=data_dir)


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _cmd_init(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    settings.ensure_data_dir()
    manifest = default_fixtures(settings.data_dir)
    write_fixtures(settings.data_dir, manifest)
    budget = default_budget(hardware=args.hardware, margin=args.margin)
    budget_path = settings.data_dir / "benchmark" / "budgets.json"
    write_budget(budget_path, budget)
    if args.with_sine_fixtures:
        for fixture in manifest.asr:
            write_sine_fixture(Path(fixture.path))
    if args.synth_asr:
        try:
            service = create_provider_service(settings)
            results = asyncio.run(
                synth_asr_fixtures(settings, service, manifest, force=True)
            )
        except Exception as exc:  # noqa: BLE001 - init must not fail on optional synthesis
            print(f"warning: ASR fixture synthesis failed: {exc}", file=sys.stderr)
            results = [("asr", "failed")]
    _print_json(
        {
            "ok": True,
            "fixtures": str(settings.data_dir / "benchmark" / "fixtures.json"),
            "budget": str(budget_path),
            "hardware": args.hardware,
            "asr_fixtures": dict(results),
            "note": "ASR fixtures need real 16 kHz mono PCM16 WAV files at their manifest paths",
        }
    )
    return 0


def _parse_capabilities(value: str | None) -> tuple[StageCapability, ...]:
    if not value:
        return ("asr", "llm", "tts")
    capabilities: list[StageCapability] = []
    for item in value.split(","):
        capability = item.strip().lower()
        if capability not in {"asr", "llm", "tts"}:
            raise ValueError(f"unknown capability: {capability}")
        capabilities.append(capability)  # type: ignore[arg-type]
    return tuple(capabilities)


def _cmd_run(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    settings.ensure_data_dir()
    manifest = load_fixtures(settings.data_dir)
    tuning = load_tuning(args.tuning) if args.tuning else TuningProfile()
    if args.track == "stage":
        service = create_provider_service(settings)
        run, samples = asyncio.run(
            run_stage_benchmark(
                settings,
                service,
                manifest,
                repeat=args.repeat,
                capabilities=_parse_capabilities(args.capabilities),
                tuning=tuning,
            )
        )
    else:
        if args.tuning:
            raise ValueError(
                "session track tuning must be applied to the running Agent Worker "
                "configuration; rerun the benchmark without --tuning"
            )
        run, samples = asyncio.run(
            run_session_benchmark(
                settings,
                manifest,
                repeat=args.repeat,
                timeout_seconds=args.timeout,
                tuning=tuning,
            )
        )
    _print_json(
        {
            "run_id": run.run_id,
            "track": run.track,
            "status": run.status,
            "samples": len(samples),
            "stages": {key: value.to_dict() for key, value in run.stages.items()},
            "samples_path": run.samples_path,
        }
    )
    return 0 if run.status == "completed" else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    for run_id in (args.base, args.current):
        if not validate_run_id(run_id):
            raise ValueError(f"invalid run id: {run_id}")
    base = load_run_document(settings.data_dir, args.base)
    current = load_run_document(settings.data_dir, args.current)
    if base is None:
        raise FileNotFoundError(f"base run not found: {args.base}")
    if current is None:
        raise FileNotFoundError(f"current run not found: {args.current}")
    if args.budget:
        budget = load_budget(args.budget)
    else:
        budget = budget_from_run(base, margin=args.margin)
    verdicts = compare_budget(current, budget, base=base)
    passed = budget_passed(verdicts)
    _print_json(
        {
            "base": args.base,
            "current": args.current,
            "passed": passed,
            "verdicts": [verdict.to_dict() for verdict in verdicts],
        }
    )
    if args.write_budget:
        budget_path = args.budget or settings.data_dir / "benchmark" / "budgets.json"
        write_budget(budget_path, budget_from_run(base, margin=args.margin))
        print(f"wrote budget: {budget_path}", file=sys.stderr)
    return 0 if passed else 1


def _cmd_report(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    if not validate_run_id(args.run):
        raise ValueError(f"invalid run id: {args.run}")
    run = load_run_document(settings.data_dir, args.run)
    if run is None:
        raise FileNotFoundError(f"run not found: {args.run}")
    _print_json(run.to_dict())
    return 0


def _cmd_runs(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    _print_json({"items": [run.list_summary() for run in list_runs(settings.data_dir)]})
    return 0


def _cmd_tuning(_args: argparse.Namespace) -> int:
    print(render_guide())
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="evatar-framework-benchmark",
        description="Reproducible edge performance benchmarks for EvatarFramework",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init = subparsers.add_parser("init", help="create fixtures, budget template, and hardware profile")
    init.add_argument("--data-dir", type=Path, default=None)
    init.add_argument("--hardware", default="dev-machine")
    init.add_argument("--margin", type=float, default=0.15)
    init.add_argument("--with-sine-fixtures", action="store_true", help="write deterministic placeholder WAVs")
    init.add_argument("--synth-asr", action="store_true", help="synthesize missing ASR fixtures with the default TTS provider")
    init.set_defaults(func=_cmd_init)

    run = subparsers.add_parser("run", help="run a stage or scripted session benchmark")
    run.add_argument("--data-dir", type=Path, default=None)
    run.add_argument("--track", choices=("stage", "session"), required=True)
    run.add_argument("--repeat", type=int, default=3)
    run.add_argument("--capabilities", default=None, help="comma-separated asr,llm,tts (stage only)")
    run.add_argument("--tuning", type=Path, default=None, help="JSON tuning profile (stage only)")
    run.add_argument("--timeout", type=float, default=30.0, help="session track timeout in seconds")
    run.set_defaults(func=_cmd_run)

    compare = subparsers.add_parser("compare", help="compare a run against a budget and baseline")
    compare.add_argument("--data-dir", type=Path, default=None)
    compare.add_argument("--base", required=True)
    compare.add_argument("--current", required=True)
    compare.add_argument("--budget", type=Path, default=None)
    compare.add_argument("--margin", type=float, default=0.15)
    compare.add_argument("--write-budget", action="store_true", help="persist baseline targets into the budget file")
    compare.set_defaults(func=_cmd_compare)

    report = subparsers.add_parser("report", help="print a run document")
    report.add_argument("--data-dir", type=Path, default=None)
    report.add_argument("--run", required=True)
    report.set_defaults(func=_cmd_report)

    runs = subparsers.add_parser("runs", help="list recorded benchmark runs")
    runs.add_argument("--data-dir", type=Path, default=None)
    runs.set_defaults(func=_cmd_runs)

    tuning = subparsers.add_parser("tuning", help="print the latency optimization guide")
    tuning.set_defaults(func=_cmd_tuning)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        exit_code = args.func(args)
    except (ValueError, FileNotFoundError, ProviderContractError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        exit_code = 2
    raise SystemExit(exit_code)
