"""Command-line entry point of the factory (console script `factory`).

`factory run <tasks_md> --dry-run [--json]` plans every tracked task of an OpenSpec
`tasks.md` and simulates the pending ones without calling any model. Exit codes: 0 success,
1 domain error (missing tasks file, invalid models config, invalid tier annotation), 2 usage
error, including a missing `--dry-run`.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from orchestrator.config import ConfigError, load_models_config
from orchestrator.graph import RunReport, run_dry_run
from orchestrator.router import ModelRouter
from orchestrator.routing import InvalidTierAnnotationError
from orchestrator.tasks import TasksFileError

EXIT_OK: Final = 0
EXIT_ERROR: Final = 1
EXIT_USAGE: Final = 2

NO_GROUP: Final = "(no group)"
"""Heading of the tasks that no `## ` heading precedes, in the human report."""


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the `factory` command."""
    parser = argparse.ArgumentParser(
        prog="factory",
        description="Run OpenSpec task lists through the factory.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser(
        "run",
        help="Run the tasks of an OpenSpec tasks.md file (dry run only).",
        description=(
            "Plan every tracked task of an OpenSpec tasks.md file and simulate the pending "
            "ones. Only dry runs are supported: no model is called and no API key is needed."
        ),
    )
    run.add_argument("tasks_md", type=Path, help="Path to the OpenSpec tasks.md file.")
    run.add_argument(
        "--dry-run",
        action="store_true",
        help="Required: simulate the tasks and report the model each would run on.",
    )
    run.add_argument(
        "--json",
        action="store_true",
        help="Print the report as one JSON document instead of text.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and dispatch the subcommand; return the exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    command: str = args.command
    if command == "run":
        tasks_md: Path = args.tasks_md
        dry_run: bool = args.dry_run
        as_json: bool = args.json
        return run_command(tasks_md, dry_run=dry_run, as_json=as_json)
    parser.error(f"unknown command: {command}")


def run_command(tasks_md: Path, *, dry_run: bool, as_json: bool) -> int:
    """Run `factory run`: report on stdout or error on stderr; return the exit code."""
    if not dry_run:
        _print_error("only dry runs are supported; pass --dry-run")
        return EXIT_USAGE
    try:
        router = ModelRouter(load_models_config())
        report = run_dry_run(tasks_md, router)
    except (ConfigError, TasksFileError, InvalidTierAnnotationError) as exc:
        _print_error(str(exc))
        return EXIT_ERROR
    if as_json:
        print(report.model_dump_json(indent=2))
    else:
        print(format_report(tasks_md, report))
    return EXIT_OK


def format_report(tasks_md: Path, report: RunReport) -> str:
    """Render `report` as text: a summary, then each task under its group, in file order."""
    counts = report.counts
    lines = [
        f"Dry run of {tasks_md}",
        f"{len(report.tasks)} tracked tasks: {counts.simulated} simulated, "
        f"{counts.skipped} skipped",
    ]
    group: str | None = None
    for index, result in enumerate(report.tasks):
        if index == 0 or result.group != group:
            group = result.group
            lines += ["", group if group is not None else NO_GROUP]
        details = f"line {result.line}, tier {result.tier} ({result.tier_source})"
        if result.planned_model is not None:
            details += f", planned model {result.planned_model}"
        lines.append(f"  {result.id} [{result.status}] {result.description}")
        lines.append(f"      {details}")
    return "\n".join(lines)


def _print_error(message: str) -> None:
    print(f"factory run: error: {message}", file=sys.stderr)
