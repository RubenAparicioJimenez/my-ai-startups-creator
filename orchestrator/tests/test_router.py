"""Tests for ModelRouter with an injected fake completion function (no provider is called)."""

import logging
from collections.abc import Callable

import litellm
import pytest
from litellm.exceptions import (
    APIConnectionError,
    APIError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
    Timeout,
)

from orchestrator.config import Deployment, ModelsConfig, Tier, TiersConfig
from orchestrator.router import (
    ChatMessage,
    MissingApiKeyError,
    ModelRouter,
    RateLimitExhaustedError,
    UnexpectedResponseError,
    UnknownTierError,
)

FAST_A = Deployment(model="groq/fast-a", api_key_env="FACTORY_TEST_FAST_KEY")
FAST_B = Deployment(model="ollama/fast-b", api_base="http://localhost:11434")
CODE_A = Deployment(model="openrouter/code-a", api_key_env="FACTORY_TEST_CODE_KEY", timeout_s=12)
CODE_B = Deployment(model="openrouter/code-b", api_key_env="FACTORY_TEST_CODE_B_KEY")
REASONING_A = Deployment(model="ollama/reasoning-a", api_base="http://localhost:11434")

CONFIG = ModelsConfig(
    tiers=TiersConfig(fast=(FAST_A, FAST_B), code=(CODE_A, CODE_B), reasoning=(REASONING_A,))
)
KEYS = {
    "FACTORY_TEST_FAST_KEY": "fast-key",
    "FACTORY_TEST_CODE_KEY": "code-key",
    "FACTORY_TEST_CODE_B_KEY": "code-b-key",
}
MESSAGES = [
    ChatMessage(role="system", content="Be brief."),
    ChatMessage(role="user", content="Say hi."),
]

type Outcome = str | Exception | Callable[[], object]


def response(text: str | None) -> litellm.ModelResponse:
    message = litellm.Message(content=text, role="assistant")
    return litellm.ModelResponse(choices=[litellm.Choices(message=message)], model="fake")


def rate_limit(model: str) -> Exception:
    return RateLimitError(message="rate limited", llm_provider="fake", model=model)


def api_error(model: str, status: int) -> Exception:
    return APIError(status_code=status, message="provider error", llm_provider="fake", model=model)


class FakeCompletion:
    """Stands in for `litellm.completion`: records each call and plays a scripted outcome."""

    def __init__(self, outcomes: dict[str, Outcome]) -> None:
        self.outcomes = outcomes
        self.calls: list[dict[str, object]] = []

    @property
    def models(self) -> list[object]:
        return [call["model"] for call in self.calls]

    def __call__(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        model = kwargs["model"]
        assert isinstance(model, str)
        outcome = self.outcomes[model]
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, str):
            return response(outcome)
        return outcome()


@pytest.fixture(autouse=True)
def api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in KEYS.items():
        monkeypatch.setenv(name, value)


def make_router(outcomes: dict[str, Outcome]) -> tuple[ModelRouter, FakeCompletion]:
    fake = FakeCompletion(outcomes)
    return ModelRouter(CONFIG, completion_fn=fake), fake


def test_first_deployment_succeeds() -> None:
    router, fake = make_router({CODE_A.model: "from A", CODE_B.model: "from B"})

    completion = router.complete(Tier.CODE, MESSAGES)

    assert completion.text == "from A"
    assert fake.calls == [
        {
            "model": CODE_A.model,
            "messages": [
                {"role": "system", "content": "Be brief."},
                {"role": "user", "content": "Say hi."},
            ],
            "timeout": 12,
            "num_retries": 0,
            "max_retries": 0,
            "api_key": "code-key",
        }
    ]


def test_rate_limit_error_then_success() -> None:
    router, fake = make_router({FAST_A.model: rate_limit(FAST_A.model), FAST_B.model: "from B"})

    completion = router.complete(Tier.FAST, MESSAGES)

    assert completion.text == "from B"
    assert fake.models == [FAST_A.model, FAST_B.model]


def test_api_error_with_status_429_then_success() -> None:
    router, fake = make_router({CODE_A.model: api_error(CODE_A.model, 429), CODE_B.model: "B"})

    completion = router.complete(Tier.CODE, MESSAGES)

    assert completion.text == "B"
    assert fake.models == [CODE_A.model, CODE_B.model]


def test_fallback_sends_the_same_request() -> None:
    router, fake = make_router({CODE_A.model: rate_limit(CODE_A.model), CODE_B.model: "B"})

    router.complete(Tier.CODE, MESSAGES)

    first, second = fake.calls
    assert second["messages"] == first["messages"]
    assert second["api_key"] == "code-b-key"


def test_all_deployments_rate_limited() -> None:
    router, fake = make_router(
        {CODE_A.model: rate_limit(CODE_A.model), CODE_B.model: api_error(CODE_B.model, 429)}
    )

    with pytest.raises(RateLimitExhaustedError) as exc_info:
        router.complete(Tier.CODE, MESSAGES)

    error = exc_info.value
    assert error.tier is Tier.CODE
    assert error.tried == (CODE_A, CODE_B)
    assert "tier 'code'" in str(error)
    assert f"tried in order: {CODE_A.model}, {CODE_B.model}" in str(error)
    assert fake.models == [CODE_A.model, CODE_B.model]


def test_no_cross_tier_fallback() -> None:
    outcomes: dict[str, Outcome] = {
        FAST_A.model: rate_limit(FAST_A.model),
        FAST_B.model: rate_limit(FAST_B.model),
        CODE_A.model: "code",
        CODE_B.model: "code",
        REASONING_A.model: "reasoning",
    }
    router, fake = make_router(outcomes)

    with pytest.raises(RateLimitExhaustedError):
        router.complete(Tier.FAST, MESSAGES)

    assert fake.models == [FAST_A.model, FAST_B.model]


def test_authentication_error_does_not_fall_back() -> None:
    auth_error = AuthenticationError(message="invalid key", llm_provider="fake", model=CODE_A.model)
    router, fake = make_router({CODE_A.model: auth_error, CODE_B.model: "B"})

    with pytest.raises(AuthenticationError) as exc_info:
        router.complete(Tier.CODE, MESSAGES)

    assert exc_info.value is auth_error
    assert exc_info.value.status_code == 401
    assert fake.models == [CODE_A.model]


class StatusError(Exception):
    """Not a LiteLLM exception, even though it carries a 429 status code."""

    status_code = 429


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(api_error(CODE_A.model, 500), id="api-error-500"),
        pytest.param(api_error(CODE_A.model, 403), id="api-error-403"),
        pytest.param(
            BadRequestError(message="bad", model=CODE_A.model, llm_provider="fake"),
            id="bad-request-400",
        ),
        pytest.param(
            Timeout(message="slow", model=CODE_A.model, llm_provider="fake"), id="timeout"
        ),
        pytest.param(
            APIConnectionError(message="down", llm_provider="fake", model=CODE_A.model),
            id="connection",
        ),
        pytest.param(RuntimeError("boom"), id="runtime-error"),
        pytest.param(StatusError("not litellm"), id="non-litellm-429"),
    ],
)
def test_other_errors_do_not_fall_back(error: Exception) -> None:
    router, fake = make_router({CODE_A.model: error, CODE_B.model: "B"})

    with pytest.raises(type(error)) as exc_info:
        router.complete(Tier.CODE, MESSAGES)

    assert exc_info.value is error
    assert fake.models == [CODE_A.model]


@pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
def test_missing_key_variable(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    config = ModelsConfig(
        tiers=TiersConfig(
            fast=(Deployment(model="groq/a", api_key_env="GROQ_API_KEY"), FAST_B),
            code=(CODE_A,),
            reasoning=(REASONING_A,),
        )
    )
    if value is None:
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GROQ_API_KEY", value)
    fake = FakeCompletion({"groq/a": "A", FAST_B.model: "B"})

    with pytest.raises(MissingApiKeyError, match="GROQ_API_KEY") as exc_info:
        ModelRouter(config, completion_fn=fake).complete(Tier.FAST, MESSAGES)

    assert exc_info.value.variable == "GROQ_API_KEY"
    assert fake.calls == []


def test_missing_key_on_fallback_deployment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FACTORY_TEST_CODE_B_KEY")
    router, fake = make_router({CODE_A.model: rate_limit(CODE_A.model), CODE_B.model: "B"})

    with pytest.raises(MissingApiKeyError, match="FACTORY_TEST_CODE_B_KEY"):
        router.complete(Tier.CODE, MESSAGES)

    assert fake.models == [CODE_A.model]


def test_keyless_deployment_is_called_without_a_key() -> None:
    router, fake = make_router({REASONING_A.model: "local"})

    completion = router.complete(Tier.REASONING, MESSAGES)

    assert completion.text == "local"
    (call,) = fake.calls
    assert "api_key" not in call
    assert call["api_base"] == "http://localhost:11434"
    assert call["timeout"] == 60


def test_deployment_without_api_base_omits_it() -> None:
    router, fake = make_router({CODE_A.model: "A"})

    router.complete(Tier.CODE, MESSAGES)

    assert "api_base" not in fake.calls[0]


def test_unknown_tier() -> None:
    router, fake = make_router({})

    with pytest.raises(UnknownTierError) as exc_info:
        router.complete("turbo", MESSAGES)

    assert str(exc_info.value) == "unknown tier 'turbo'; valid tiers: fast, code, reasoning"
    assert fake.calls == []


def test_tier_name_as_string() -> None:
    router, fake = make_router({CODE_A.model: "A"})

    assert router.complete("code", MESSAGES).text == "A"
    assert fake.models == [CODE_A.model]


def test_planned_deployment_is_the_first_of_the_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in KEYS:
        monkeypatch.delenv(name)
    router, fake = make_router({})

    assert router.planned_deployment(Tier.FAST) == FAST_A
    assert router.planned_deployment("code") == CODE_A
    assert router.planned_deployment(Tier.REASONING) == REASONING_A
    assert fake.calls == []


def test_planned_deployment_rejects_unknown_tier() -> None:
    router, _ = make_router({})

    with pytest.raises(UnknownTierError, match="fast, code, reasoning"):
        router.planned_deployment("turbo")


def test_empty_content_becomes_empty_text() -> None:
    router, _ = make_router({CODE_A.model: lambda: response(None)})

    assert router.complete(Tier.CODE, MESSAGES).text == ""


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param({"choices": []}, id="no-choices"),
        pytest.param({"unexpected": True}, id="no-choices-key"),
    ],
)
def test_unexpected_response(raw: dict[str, object]) -> None:
    router, fake = make_router({CODE_A.model: lambda: raw, CODE_B.model: "B"})

    with pytest.raises(UnexpectedResponseError, match=CODE_A.model):
        router.complete(Tier.CODE, MESSAGES)

    assert fake.models == [CODE_A.model]


def test_default_completion_function_is_litellm() -> None:
    assert ModelRouter.__init__.__defaults__ == (litellm.completion,)


ROUTER_LOGGER = "orchestrator.router"


def fallback_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == ROUTER_LOGGER and record.levelno == logging.WARNING
    ]


def test_completion_reports_the_first_deployment(caplog: pytest.LogCaptureFixture) -> None:
    router, _ = make_router({CODE_A.model: "A", CODE_B.model: "B"})

    with caplog.at_level(logging.WARNING, logger=ROUTER_LOGGER):
        completion = router.complete(Tier.CODE, MESSAGES)

    assert completion.deployment == CODE_A
    assert fallback_warnings(caplog) == []


def test_completion_after_a_fallback(caplog: pytest.LogCaptureFixture) -> None:
    router, _ = make_router({FAST_A.model: rate_limit(FAST_A.model), FAST_B.model: "from B"})

    with caplog.at_level(logging.WARNING, logger=ROUTER_LOGGER):
        completion = router.complete(Tier.FAST, MESSAGES)

    assert completion.deployment == FAST_B
    assert completion.text == "from B"
    (message,) = fallback_warnings(caplog)
    assert "tier fast" in message
    assert FAST_A.model in message
    assert FAST_B.model in message
    assert message.index(FAST_A.model) < message.index(FAST_B.model)


def test_one_warning_per_fallback(caplog: pytest.LogCaptureFixture) -> None:
    first = Deployment(model="groq/first")
    second = Deployment(model="groq/second")
    third = Deployment(model="ollama/third")
    config = ModelsConfig(
        tiers=TiersConfig(fast=(first, second, third), code=(CODE_A,), reasoning=(REASONING_A,))
    )
    fake = FakeCompletion(
        {
            first.model: rate_limit(first.model),
            second.model: api_error(second.model, 429),
            third.model: rate_limit(third.model),
        }
    )

    with (
        caplog.at_level(logging.WARNING, logger=ROUTER_LOGGER),
        pytest.raises(RateLimitExhaustedError),
    ):
        ModelRouter(config, completion_fn=fake).complete(Tier.FAST, MESSAGES)

    assert fallback_warnings(caplog) == [
        "tier fast: deployment groq/first is rate-limited (HTTP 429); falling back to groq/second",
        "tier fast: deployment groq/second is rate-limited (HTTP 429); "
        "falling back to ollama/third",
    ]


def test_no_warning_when_an_error_propagates(caplog: pytest.LogCaptureFixture) -> None:
    router, _ = make_router({CODE_A.model: api_error(CODE_A.model, 500), CODE_B.model: "B"})

    with caplog.at_level(logging.WARNING, logger=ROUTER_LOGGER), pytest.raises(APIError):
        router.complete(Tier.CODE, MESSAGES)

    assert fallback_warnings(caplog) == []
