"""Tiered model router: walks a tier's deployments in order and falls back only on HTTP 429."""

import logging
import os
from typing import Final, Literal, Protocol, TypedDict

import litellm
from litellm.exceptions import LITELLM_EXCEPTION_TYPES, RateLimitError
from pydantic import BaseModel, ConfigDict, ValidationError

from orchestrator.config import Deployment, ModelsConfig, Tier

logger: Final = logging.getLogger(__name__)

RATE_LIMIT_STATUS: Final = 429
_LITELLM_EXCEPTIONS: Final = tuple(LITELLM_EXCEPTION_TYPES)


class RouterError(Exception):
    """Base class of the errors the router raises itself."""


class UnknownTierError(RouterError, ValueError):
    """The requested tier is not one of the configured tier names."""

    def __init__(self, tier: str) -> None:
        valid = ", ".join(t.value for t in Tier)
        super().__init__(f"unknown tier {tier!r}; valid tiers: {valid}")
        self.tier = tier


class MissingApiKeyError(RouterError):
    """A deployment names an API key variable that is unset or empty."""

    def __init__(self, deployment: Deployment, variable: str) -> None:
        super().__init__(
            f"deployment {deployment.model!r} needs the API key in environment variable "
            f"{variable}, which is unset or empty"
        )
        self.deployment = deployment
        self.variable = variable


class RateLimitExhaustedError(RouterError):
    """Every deployment of a tier answered HTTP 429."""

    def __init__(self, tier: Tier, tried: tuple[Deployment, ...]) -> None:
        models = ", ".join(d.model for d in tried)
        super().__init__(
            f"every deployment of tier {tier.value!r} is rate-limited (HTTP 429); "
            f"tried in order: {models}"
        )
        self.tier = tier
        self.tried = tried


class UnexpectedResponseError(RouterError):
    """A provider answered, but the response holds no chat completion."""


class ChatMessage(BaseModel):
    """One message of a chat completion request."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class Completion(BaseModel):
    """The text of a successful completion and the deployment that produced it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    deployment: Deployment


class CompletionFn(Protocol):
    """The subset of `litellm.completion` the router uses."""

    def __call__(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        timeout: float,
        num_retries: int,
        max_retries: int,
        api_key: str = ...,
        api_base: str = ...,
    ) -> object: ...


class _EndpointKwargs(TypedDict, total=False):
    api_key: str
    api_base: str


class _ResponseMessage(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    content: str | None


class _ResponseChoice(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message: _ResponseMessage


class _ChatResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    choices: list[_ResponseChoice]


def _is_rate_limited(exc: Exception) -> bool:
    if isinstance(exc, RateLimitError):
        return True
    if not isinstance(exc, _LITELLM_EXCEPTIONS):
        return False
    status: object = getattr(exc, "status_code", None)
    return status == RATE_LIMIT_STATUS


class ModelRouter:
    """Sends chat completions to the deployments of a tier, in configured order.

    A deployment that answers HTTP 429 hands the same request to the next deployment of the
    same tier, without waiting. Every other error propagates at once.
    """

    def __init__(
        self, config: ModelsConfig, completion_fn: CompletionFn = litellm.completion
    ) -> None:
        self._config = config
        self._completion_fn = completion_fn

    def planned_deployment(self, tier: Tier | str) -> Deployment:
        """Return the first deployment of `tier`, the one a request tries first."""
        return self._config.deployments(self._tier(tier))[0]

    def complete(self, tier: Tier | str, messages: list[ChatMessage]) -> Completion:
        """Return the first completion a deployment of `tier` produces, and that deployment.

        Each fallback logs one warning naming the tier, the rate-limited deployment and the
        next deployment tried.

        Raises `UnknownTierError` before any call when `tier` is not a tier name,
        `MissingApiKeyError` when a deployment's key variable is unset or empty,
        `RateLimitExhaustedError` when every deployment answers HTTP 429, and re-raises any
        other provider error unchanged.
        """
        resolved = self._tier(tier)
        payload = [{"role": m.role, "content": m.content} for m in messages]
        deployments = self._config.deployments(resolved)
        for index, deployment in enumerate(deployments):
            try:
                raw = self._call(deployment, payload)
            except Exception as exc:
                if not _is_rate_limited(exc):
                    raise
                if index + 1 < len(deployments):
                    logger.warning(
                        "tier %s: deployment %s is rate-limited (HTTP 429); falling back to %s",
                        resolved.value,
                        deployment.model,
                        deployments[index + 1].model,
                    )
                continue
            return Completion(text=_completion_text(deployment, raw), deployment=deployment)
        raise RateLimitExhaustedError(resolved, deployments)

    def _call(self, deployment: Deployment, payload: list[dict[str, str]]) -> object:
        endpoint: _EndpointKwargs = {}
        if deployment.api_key_env is not None:
            key = os.environ.get(deployment.api_key_env)
            if not key:
                raise MissingApiKeyError(deployment, deployment.api_key_env)
            endpoint["api_key"] = key
        if deployment.api_base is not None:
            endpoint["api_base"] = deployment.api_base
        return self._completion_fn(
            model=deployment.model,
            messages=payload,
            timeout=deployment.timeout_s,
            num_retries=0,
            max_retries=0,
            **endpoint,
        )

    @staticmethod
    def _tier(tier: Tier | str) -> Tier:
        if isinstance(tier, Tier):
            return tier
        try:
            return Tier(tier)
        except ValueError:
            raise UnknownTierError(tier) from None


def _completion_text(deployment: Deployment, raw: object) -> str:
    """Read the text of the first choice from an untyped LiteLLM response."""
    try:
        response = _ChatResponse.model_validate(raw, from_attributes=True)
    except ValidationError as exc:
        raise UnexpectedResponseError(
            f"deployment {deployment.model!r} returned no chat completion: {exc}"
        ) from exc
    if not response.choices:
        raise UnexpectedResponseError(f"deployment {deployment.model!r} returned no choices")
    return response.choices[0].message.content or ""
