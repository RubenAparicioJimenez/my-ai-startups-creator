"""Tests for the shipped `config/models.yaml` and `.env.example`."""

import re
from pathlib import Path

import pytest

from orchestrator.config import (
    DEFAULT_MODELS_CONFIG_PATH,
    MODELS_CONFIG_ENV,
    PROJECT_DIR,
    ModelsConfig,
    Tier,
    load_models_config,
)

ENV_EXAMPLE_PATH = PROJECT_DIR / ".env.example"


@pytest.fixture
def shipped(monkeypatch: pytest.MonkeyPatch) -> ModelsConfig:
    monkeypatch.delenv(MODELS_CONFIG_ENV, raising=False)
    return load_models_config()


def test_shipped_file_is_the_default(shipped: ModelsConfig) -> None:
    assert load_models_config(DEFAULT_MODELS_CONFIG_PATH) == shipped


@pytest.mark.parametrize("tier", list(Tier))
def test_each_tier_ends_with_keyless_ollama(shipped: ModelsConfig, tier: Tier) -> None:
    last = shipped.deployments(tier)[-1]

    assert last.model.startswith("ollama/")
    assert last.api_key_env is None
    assert last.api_base == "http://localhost:11434"


@pytest.mark.parametrize("tier", list(Tier))
def test_remote_deployments_name_known_key_variables(shipped: ModelsConfig, tier: Tier) -> None:
    for deployment in shipped.deployments(tier)[:-1]:
        assert deployment.api_key_env in {"GROQ_API_KEY", "OPENROUTER_API_KEY"}


def test_env_example_lists_every_key_variable(shipped: ModelsConfig) -> None:
    text = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    declared = set(re.findall(r"^([A-Z][A-Z0-9_]*)=$", text, flags=re.MULTILINE))
    used = {
        deployment.api_key_env
        for tier in Tier
        for deployment in shipped.deployments(tier)
        if deployment.api_key_env is not None
    }

    assert used <= declared
    assert declared == {"GROQ_API_KEY", "OPENROUTER_API_KEY"}


def test_env_example_holds_no_values() -> None:
    lines = ENV_EXAMPLE_PATH.read_text(encoding="utf-8").splitlines()
    assignments = [line for line in lines if line and not line.startswith("#")]

    assert assignments
    assert all(line.endswith("=") for line in assignments)


def test_shipped_paths_are_inside_the_project() -> None:
    assert Path(DEFAULT_MODELS_CONFIG_PATH).is_file()
    assert ENV_EXAMPLE_PATH.is_file()
