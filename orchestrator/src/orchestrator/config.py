"""Models configuration: the three tiers and their ordered model deployments.

The configuration lives in `orchestrator/config/models.yaml`. The environment variable
`FACTORY_MODELS_CONFIG` points the loader to another file.
"""

import os
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final, assert_never

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import ErrorDetails

MODELS_CONFIG_ENV: Final = "FACTORY_MODELS_CONFIG"
"""Environment variable that overrides the path of the models configuration file."""

PROJECT_DIR: Final = Path(__file__).resolve().parents[2]
"""The `orchestrator/` project directory (this file is `src/orchestrator/config.py`)."""

DEFAULT_MODELS_CONFIG_PATH: Final = PROJECT_DIR / "config" / "models.yaml"
"""Default models configuration file, independent of the working directory."""

DEFAULT_TIMEOUT_S: Final = 60.0

ENV_VAR_NAME_PATTERN: Final = r"^[A-Za-z_][A-Za-z0-9_]*$"


class Tier(StrEnum):
    """Capability tier of a completion request."""

    FAST = "fast"
    CODE = "code"
    REASONING = "reasoning"


class ConfigError(Exception):
    """The models configuration file is missing, unreadable or invalid."""


class Deployment(BaseModel):
    """One model endpoint of a tier, as LiteLLM addresses it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model: Annotated[str, Field(min_length=1)]
    """LiteLLM model string, for example `groq/llama-3.1-8b-instant`."""

    api_key_env: Annotated[str, Field(pattern=ENV_VAR_NAME_PATTERN)] | None = None
    """Name of the environment variable that holds the API key; `None` for keyless endpoints."""

    api_base: Annotated[str, Field(min_length=1)] | None = None
    """Base URL of the endpoint; `None` uses the provider's default."""

    timeout_s: Annotated[float, Field(gt=0)] = DEFAULT_TIMEOUT_S
    """Request timeout in seconds."""


class TiersConfig(BaseModel):
    """The ordered deployments of each tier. Every tier is required and non-empty."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fast: tuple[Deployment, ...]
    code: tuple[Deployment, ...]
    reasoning: tuple[Deployment, ...]

    @field_validator("fast", "code", "reasoning")
    @classmethod
    def _not_empty(cls, deployments: tuple[Deployment, ...]) -> tuple[Deployment, ...]:
        # An "after" validator: it runs only when every deployment is valid, so an invalid
        # deployment is not also reported as an empty tier.
        if not deployments:
            raise ValueError("must list at least one deployment")
        return deployments


class ModelsConfig(BaseModel):
    """Root of the models configuration file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tiers: TiersConfig

    def deployments(self, tier: Tier) -> tuple[Deployment, ...]:
        """Return the deployments of `tier`, in configured order."""
        match tier:
            case Tier.FAST:
                return self.tiers.fast
            case Tier.CODE:
                return self.tiers.code
            case Tier.REASONING:
                return self.tiers.reasoning
            case _:
                assert_never(tier)


def resolve_models_config_path() -> Path:
    """Return the path in `FACTORY_MODELS_CONFIG` when it is set and non-empty, else the default."""
    override = os.environ.get(MODELS_CONFIG_ENV)
    if override:
        return Path(override)
    return DEFAULT_MODELS_CONFIG_PATH


def load_models_config(path: Path | None = None) -> ModelsConfig:
    """Load and validate the models configuration.

    `path` defaults to `resolve_models_config_path()`. Raises `ConfigError` with a message
    naming the file and the problem when the file is missing, unreadable, not valid YAML or
    does not match the schema (missing or empty tier, unknown key, wrong type).
    """
    config_path = resolve_models_config_path() if path is None else path
    try:
        text = config_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"models config not found: {config_path}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read models config {config_path}: {exc.strerror}") from exc

    try:
        raw: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"models config {config_path} is not valid YAML: {exc}") from exc

    try:
        return ModelsConfig.model_validate(raw)
    except ValidationError as exc:
        problems = "\n".join(f"  - {_describe(error)}" for error in exc.errors())
        raise ConfigError(f"invalid models config {config_path}:\n{problems}") from exc


def _describe(error: ErrorDetails) -> str:
    location = ".".join(str(part) for part in error["loc"]) or "<root>"
    match error["type"]:
        case "extra_forbidden":
            message = "unknown key"
        case "missing":
            message = "missing required key"
        case "value_error":
            message = error["msg"].removeprefix("Value error, ")
        case _:
            message = error["msg"]
    return f"{location}: {message}"
