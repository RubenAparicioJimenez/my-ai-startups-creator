"""Tests for the models configuration loader."""

from pathlib import Path

import pytest

from orchestrator.config import (
    DEFAULT_MODELS_CONFIG_PATH,
    DEFAULT_TIMEOUT_S,
    MODELS_CONFIG_ENV,
    ConfigError,
    Deployment,
    Tier,
    load_models_config,
    resolve_models_config_path,
)

VALID_CONFIG = """\
tiers:
  fast:
    - model: groq/fast-a
      api_key_env: GROQ_API_KEY
    - model: ollama/fast-b
      api_base: http://localhost:11434
  code:
    - model: openrouter/code-a
      api_key_env: OPENROUTER_API_KEY
      timeout_s: 30
  reasoning:
    - model: ollama/reasoning-a
      api_base: http://localhost:11434
"""


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_file_loads(tmp_path: Path) -> None:
    config = load_models_config(write_config(tmp_path, VALID_CONFIG))

    assert config.deployments(Tier.FAST) == (
        Deployment(model="groq/fast-a", api_key_env="GROQ_API_KEY"),
        Deployment(model="ollama/fast-b", api_base="http://localhost:11434"),
    )
    assert config.deployments(Tier.CODE) == (
        Deployment(model="openrouter/code-a", api_key_env="OPENROUTER_API_KEY", timeout_s=30),
    )
    assert [d.model for d in config.deployments(Tier.REASONING)] == ["ollama/reasoning-a"]


def test_optional_fields_default(tmp_path: Path) -> None:
    config = load_models_config(write_config(tmp_path, VALID_CONFIG))

    keyless = config.deployments(Tier.REASONING)[0]
    assert keyless.api_key_env is None
    assert keyless.timeout_s == DEFAULT_TIMEOUT_S == 60
    assert config.deployments(Tier.FAST)[0].api_base is None


def test_default_path_is_project_config_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(MODELS_CONFIG_ENV, raising=False)
    monkeypatch.chdir(tmp_path)

    expected = Path(__file__).resolve().parents[1] / "config" / "models.yaml"
    assert resolve_models_config_path() == DEFAULT_MODELS_CONFIG_PATH == expected


def test_empty_override_uses_default_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MODELS_CONFIG_ENV, "")

    assert resolve_models_config_path() == DEFAULT_MODELS_CONFIG_PATH


def test_override_path_is_read(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = write_config(tmp_path, VALID_CONFIG)
    monkeypatch.setenv(MODELS_CONFIG_ENV, str(path))

    assert resolve_models_config_path() == path
    assert load_models_config().deployments(Tier.FAST)[0].model == "groq/fast-a"


def test_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "absent.yaml"

    with pytest.raises(ConfigError, match="not found") as exc_info:
        load_models_config(path)

    assert str(path) in str(exc_info.value)


def test_missing_override_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "absent.yaml"
    monkeypatch.setenv(MODELS_CONFIG_ENV, str(path))

    with pytest.raises(ConfigError, match="not found") as exc_info:
        load_models_config()

    assert str(path) in str(exc_info.value)


def test_directory_instead_of_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read models config"):
        load_models_config(tmp_path)


def test_malformed_yaml(tmp_path: Path) -> None:
    path = write_config(tmp_path, "tiers:\n  fast: [\n")

    with pytest.raises(ConfigError, match="not valid YAML") as exc_info:
        load_models_config(path)

    assert str(path) in str(exc_info.value)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("", "<root>: Input should be a valid dictionary", id="empty-file"),
        pytest.param("- model: x\n", "<root>: Input should be a valid dictionary", id="list"),
        pytest.param("{}\n", "tiers: missing required key", id="no-tiers"),
    ],
)
def test_wrong_root(tmp_path: Path, text: str, expected: str) -> None:
    with pytest.raises(ConfigError, match="invalid models config") as exc_info:
        load_models_config(write_config(tmp_path, text))

    assert expected in str(exc_info.value)


def test_missing_tier(tmp_path: Path) -> None:
    text = VALID_CONFIG.split("  reasoning:")[0]

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    assert "tiers.reasoning: missing required key" in str(exc_info.value)


@pytest.mark.parametrize(
    ("empty", "expected"),
    [
        pytest.param("[]", "tiers.reasoning: must list at least one deployment", id="empty-list"),
        pytest.param("", "tiers.reasoning: Input should be a valid tuple", id="null"),
    ],
)
def test_empty_tier(tmp_path: Path, empty: str, expected: str) -> None:
    text = VALID_CONFIG.split("  reasoning:")[0] + f"  reasoning: {empty}\n"

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    message = str(exc_info.value)
    assert expected in message
    assert "tiers.fast" not in message
    assert "tiers.code" not in message


def test_invalid_deployment_is_not_reported_as_empty_tier(tmp_path: Path) -> None:
    text = VALID_CONFIG.replace("      timeout_s: 30\n", "      region: eu\n")

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    message = str(exc_info.value)
    assert "tiers.code.0.region: unknown key" in message
    assert "at least one deployment" not in message


def test_unknown_tier(tmp_path: Path) -> None:
    text = VALID_CONFIG + "  turbo:\n    - model: ollama/turbo\n"

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    assert "tiers.turbo: unknown key" in str(exc_info.value)


def test_unknown_top_level_key(tmp_path: Path) -> None:
    text = VALID_CONFIG + "version: 2\n"

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    assert "version: unknown key" in str(exc_info.value)


def test_key_value_in_file_is_rejected(tmp_path: Path) -> None:
    secret = "sk-not-a-real-key"
    text = VALID_CONFIG.replace("      api_key_env: GROQ_API_KEY\n", f"      api_key: {secret}\n")

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    message = str(exc_info.value)
    assert "tiers.fast.0.api_key: unknown key" in message
    assert secret not in message


def test_api_key_env_must_be_a_variable_name(tmp_path: Path) -> None:
    text = VALID_CONFIG.replace("api_key_env: GROQ_API_KEY", "api_key_env: gsk-abc-123")

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    message = str(exc_info.value)
    assert "tiers.fast.0.api_key_env" in message
    assert "gsk-abc-123" not in message


@pytest.mark.parametrize(
    ("old", "new", "location"),
    [
        pytest.param(
            "model: openrouter/code-a", 'model: ""', "tiers.code.0.model", id="empty-model"
        ),
        pytest.param("timeout_s: 30", "timeout_s: 0", "tiers.code.0.timeout_s", id="zero-timeout"),
        pytest.param(
            "timeout_s: 30", "timeout_s: soon", "tiers.code.0.timeout_s", id="text-timeout"
        ),
    ],
)
def test_invalid_field_values(tmp_path: Path, old: str, new: str, location: str) -> None:
    text = VALID_CONFIG.replace(old, new)

    with pytest.raises(ConfigError) as exc_info:
        load_models_config(write_config(tmp_path, text))

    assert location in str(exc_info.value)
