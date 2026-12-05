"""Smoke tests: the package imports, the CLI answers --help, litellm stays offline."""

import pytest
from litellm.litellm_core_utils.get_model_cost_map import get_model_cost_map_source_info

from orchestrator.cli import main


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "run" in capsys.readouterr().out


def test_litellm_uses_bundled_cost_map() -> None:
    source_info = get_model_cost_map_source_info()

    assert source_info["source"] == "local"
    assert source_info["is_env_forced"] is True
