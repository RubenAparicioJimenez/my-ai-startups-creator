"""Tests for `factory run <tasks_md> --dry-run [--json]` (design D7). No model is called."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from orchestrator import cli
from orchestrator.cli import EXIT_ERROR, EXIT_OK, EXIT_USAGE, main
from orchestrator.config import MODELS_CONFIG_ENV

MODELS_YAML = """\
tiers:
  fast:
    - model: groq/fast-first
      api_key_env: GROQ_API_KEY
  code:
    - model: openrouter/code-first
      api_key_env: OPENROUTER_API_KEY
    - model: ollama/code-second
      api_base: http://localhost:11434
  reasoning:
    - model: ollama/reasoning-first
      api_base: http://localhost:11434
"""
TASKS_MD = """\
# Tasks

## 1. Parser (python-builder)

- [x] 1.1 Implement the parser
- [ ] 1.2 Document the parser

## 2. Graph (python-builder)

- [ ] 2.1 Design the graph [tier: fast]
- [ ] 2.2 Promote the contract file

## Workflow follow-up

- Archive the change after review.
"""
REPORT_FIELDS = {
    "id",
    "group",
    "line",
    "description",
    "tier",
    "tier_source",
    "planned_model",
    "status",
}


@pytest.fixture(autouse=True)
def models_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(MODELS_YAML, encoding="utf-8")
    monkeypatch.setenv(MODELS_CONFIG_ENV, str(path))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    return path


def write_tasks(tmp_path: Path, text: str = TASKS_MD) -> Path:
    path = tmp_path / "tasks.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_json_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_tasks(tmp_path)

    code = main(["run", str(path), "--dry-run", "--json"])

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.err == ""
    report = json.loads(captured.out)
    assert set(report) == {"tasks", "counts"}
    assert report["counts"] == {"simulated": 3, "skipped": 1}
    assert all(set(entry) == REPORT_FIELDS for entry in report["tasks"])
    assert report["tasks"] == [
        {
            "id": "1.1",
            "group": "1. Parser (python-builder)",
            "line": 5,
            "description": "Implement the parser",
            "tier": "code",
            "tier_source": "keyword",
            "planned_model": None,
            "status": "skipped",
        },
        {
            "id": "1.2",
            "group": "1. Parser (python-builder)",
            "line": 6,
            "description": "Document the parser",
            "tier": "fast",
            "tier_source": "keyword",
            "planned_model": "groq/fast-first",
            "status": "simulated",
        },
        {
            "id": "2.1",
            "group": "2. Graph (python-builder)",
            "line": 10,
            "description": "Design the graph [tier: fast]",
            "tier": "fast",
            "tier_source": "annotation",
            "planned_model": "groq/fast-first",
            "status": "simulated",
        },
        {
            "id": "2.2",
            "group": "2. Graph (python-builder)",
            "line": 11,
            "description": "Promote the contract file",
            "tier": "code",
            "tier_source": "default",
            "planned_model": "openrouter/code-first",
            "status": "simulated",
        },
    ]


def test_human_report_lists_each_task(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_tasks(tmp_path)

    code = main(["run", str(path), "--dry-run"])

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.err == ""
    assert captured.out.splitlines() == [
        f"Dry run of {path}",
        "4 tracked tasks: 3 simulated, 1 skipped",
        "",
        "1. Parser (python-builder)",
        "  1.1 [skipped] Implement the parser",
        "      line 5, tier code (keyword)",
        "  1.2 [simulated] Document the parser",
        "      line 6, tier fast (keyword), planned model groq/fast-first",
        "",
        "2. Graph (python-builder)",
        "  2.1 [simulated] Design the graph [tier: fast]",
        "      line 10, tier fast (annotation), planned model groq/fast-first",
        "  2.2 [simulated] Promote the contract file",
        "      line 11, tier code (default), planned model openrouter/code-first",
    ]


def test_human_report_names_tasks_without_a_group(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_tasks(tmp_path, "- [ ] 1.1 Add parser\n## Later\n- [x] 2.1 Add tests\n")

    assert main(["run", str(path), "--dry-run"]) == EXIT_OK

    out = capsys.readouterr().out
    assert "\n(no group)\n  1.1 [simulated] Add parser\n" in out
    assert "\nLater\n  2.1 [skipped] Add tests\n" in out


def test_missing_dry_run_flag_exits_2_without_reading_anything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def must_not_run(*args: object, **kwargs: object) -> object:
        raise AssertionError("nothing must be read or processed without --dry-run")

    monkeypatch.setattr(cli, "load_models_config", must_not_run)
    monkeypatch.setattr(cli, "run_dry_run", must_not_run)

    code = main(["run", str(tmp_path / "does-not-exist.md")])

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert "only dry runs are supported" in captured.err


@pytest.mark.parametrize("extra", [[], ["--json"]])
def test_missing_file_exits_1_naming_the_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
) -> None:
    missing = tmp_path / "nowhere" / "tasks.md"

    code = main(["run", str(missing), "--dry-run", *extra])

    captured = capsys.readouterr()
    assert code == EXIT_ERROR
    assert captured.out == ""
    assert f"tasks file not found: {missing}" in captured.err


@pytest.mark.parametrize(
    ("models_yaml", "problem"),
    [
        (MODELS_YAML + "extra: true\n", "extra: unknown key"),
        ("tiers:\n  fast: []\n", "tiers.fast: must list at least one deployment"),
        ("tiers: [unclosed\n", "is not valid YAML"),
    ],
)
def test_invalid_models_config_exits_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    models_config: Path,
    models_yaml: str,
    problem: str,
) -> None:
    models_config.write_text(models_yaml, encoding="utf-8")
    path = write_tasks(tmp_path)

    code = main(["run", str(path), "--dry-run", "--json"])

    captured = capsys.readouterr()
    assert code == EXIT_ERROR
    assert captured.out == ""
    assert problem in captured.err
    assert str(models_config) in captured.err


def test_missing_models_config_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "no-models.yaml"
    monkeypatch.setenv(MODELS_CONFIG_ENV, str(missing))

    code = main(["run", str(write_tasks(tmp_path)), "--dry-run"])

    captured = capsys.readouterr()
    assert code == EXIT_ERROR
    assert f"models config not found: {missing}" in captured.err


def test_invalid_annotation_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    text = "\n" * 13 + "- [ ] 5.2 Wire the CLI [tier:turbo]\n"
    path = write_tasks(tmp_path, text)

    code = main(["run", str(path), "--dry-run", "--json"])

    captured = capsys.readouterr()
    assert code == EXIT_ERROR
    assert captured.out == ""
    assert "task 5.2 on line 14" in captured.err
    assert "'turbo'" in captured.err


def test_file_without_tracked_tasks_exits_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_tasks(tmp_path, "# Tasks\n\n## Workflow follow-up\n\n- Archive the change.\n")

    assert main(["run", str(path), "--dry-run", "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out) == {
        "tasks": [],
        "counts": {"simulated": 0, "skipped": 0},
    }

    assert main(["run", str(path), "--dry-run"]) == EXIT_OK
    assert "0 tracked tasks: 0 simulated, 0 skipped" in capsys.readouterr().out


def test_run_help_mentions_dry_run(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["run", "--help"])

    assert exc_info.value.code == 0
    out = capsys.readouterr().out
    assert "--dry-run" in out
    assert "--json" in out


def test_console_script_exits_with_the_return_value(tmp_path: Path) -> None:
    script = shutil.which("factory", path=str(Path(sys.executable).parent))
    assert script is not None, "the factory console script is not installed in the venv"

    usage = subprocess.run(
        [script, "run", str(tmp_path / "tasks.md")], capture_output=True, text=True, check=False
    )
    success = subprocess.run(
        [script, "run", str(write_tasks(tmp_path)), "--dry-run", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert usage.returncode == EXIT_USAGE
    assert "only dry runs are supported" in usage.stderr
    assert success.returncode == EXIT_OK
    assert json.loads(success.stdout)["counts"] == {"simulated": 3, "skipped": 1}
