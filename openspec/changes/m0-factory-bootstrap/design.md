# Design: Milestone 0, factory bootstrap

## Context

The repository holds only the constitution (`CLAUDE.md`), three subagents and an empty OpenSpec layout. `orchestrator/` and `core/` contain a README each. As of 2026-12-05 the development machine has `uv` with Python 3.12 available and no Rust toolchain. Motivation and scope are in `proposal.md`; required behavior is in `specs/`.

## Goals / Non-Goals

**Goals:**
- Each component builds and passes its Definition of Done from a clean checkout.
- The router's fallback logic and the dry-run state machine are fully covered by offline tests.
- The dry run can process this change's own `tasks.md` as an end-to-end check.

**Non-Goals:**
- Real task execution, prompt design or agent tool use.
- Rate-limit cooldowns, `Retry-After` handling, load balancing or cost tracking.
- Logging, tracing or metrics in `core/`.
- A root-level uv workspace or Cargo workspace.

## Decisions

### D1. Router: a thin loop over `litellm.completion`, not `litellm.Router`

`ModelRouter.complete(tier, messages)` walks the tier's deployments in order and calls `litellm.completion` for each. It catches rate-limit errors (see D3), logs a warning and moves to the next deployment; every other exception propagates.

- Why: the spec asks for strict behavior (fallback only on 429, same tier only, in order, no waiting). `litellm.Router` brings cooldowns, retries and fallback on other error classes; we would have to override several defaults to match the spec and test that the overrides hold. The loop is about 40 lines and every branch is testable by injecting a fake completion function.
- Alternative: `litellm.Router` with one model group per tier. Revisit when load balancing or cooldowns enter scope.

Interface (signatures only):

```python
class Tier(StrEnum):
    FAST = "fast"
    CODE = "code"
    REASONING = "reasoning"

class ModelRouter:
    def __init__(self, config: ModelsConfig, completion_fn: CompletionFn = litellm.completion) -> None: ...
    def complete(self, tier: Tier, messages: list[ChatMessage]) -> Completion: ...
    def planned_deployment(self, tier: Tier) -> Deployment: ...
```

`Completion` is our own Pydantic model (`text`, `deployment`), built from the LiteLLM response inside `complete`. Untyped LiteLLM data does not leave that method.

### D2. Synchronous API

The router and the graph are synchronous in Milestone 0. The dry run processes tasks one after another, so async buys no throughput and would add `pytest-asyncio` and event-loop handling to every test.

- Alternative: `litellm.acompletion` and an async graph. Revisit when tasks run in parallel.

### D3. What counts as a rate limit

A call is rate-limited when it raises `litellm.RateLimitError`, or any LiteLLM exception whose `status_code` is 429 (some OpenAI-compatible providers surface 429 through a generic `APIError`). The router passes `num_retries=0` and `max_retries=0` to `litellm.completion`, so neither LiteLLM nor the underlying OpenAI client retries on its own; the fallback order stays the one in the config.

### D4. Configuration file and secrets

`orchestrator/config/models.yaml`, validated by Pydantic v2 models with `extra="forbid"`. The default path resolves relative to the `orchestrator/` project directory, not the working directory. `FACTORY_MODELS_CONFIG` overrides it.

```yaml
# Illustrative; task 4.2 checks every model ID against provider docs.
tiers:
  fast:
    - model: groq/llama-3.1-8b-instant
      api_key_env: GROQ_API_KEY
    - model: ollama/llama3.2:3b
      api_base: http://localhost:11434
  code:
    - model: openrouter/qwen/qwen-2.5-coder-32b-instruct:free
      api_key_env: OPENROUTER_API_KEY
    - model: ollama/qwen2.5-coder:7b
      api_base: http://localhost:11434
  reasoning:
    - model: openrouter/deepseek/deepseek-r1:free
      api_key_env: OPENROUTER_API_KEY
    - model: ollama/deepseek-r1:8b
      api_base: http://localhost:11434
```

Deployment fields: `model` (required, LiteLLM model string), `api_key_env` (optional), `api_base` (optional), `timeout_s` (optional, default 60).

- Each tier ends with a local Ollama deployment, which has no rate limit. If Ollama is not running, its connection error propagates (D1), which is the expected signal.
- Keys live in `orchestrator/.env` (gitignored) and are loaded with `uv run --env-file .env ...`; `orchestrator/.env.example` lists the variable names. No `python-dotenv` dependency.
- Key presence is checked when a deployment is tried, not at load time, so the dry run and the tests need no keys.

### D5. Deterministic tier assignment

Order: `[tier:<name>]` annotation, then keyword rules, then `code`. Rules match whole words, case-insensitive, and are checked in this order:

| Tier        | Keywords |
|-------------|----------|
| `reasoning` | design, architect, architecture, decide, evaluate, investigate, research, plan, trade-off |
| `code`      | implement, add, create, fix, refactor, test, tests, write, build, wire, parse |
| `fast`      | document, docs, readme, rename, format, typo, changelog |

The table is a constant in the routing module. With `code` checked before `fast`, "Implement the parser and document it" goes to `code`.

- Why: reproducible, free and testable offline, which an LLM classifier is not.
- Alternative: classify with the `fast` tier. It can replace the keyword step later behind the same function signature.

### D6. LangGraph graph shape

State is a Pydantic model `RunState` (`tasks`, `plan`, `cursor`, `results`, `report`). Nodes:

```
START -> parse_tasks -> assign_tiers -> [has pending?] -> execute_next -> [has pending?] ... -> build_report -> END
```

- `assign_tiers` plans every task before any execution, so an invalid annotation fails the run with nothing executed, as the spec requires.
- `execute_next` handles one task per step, which leaves room for per-task checkpoints, retries and human review in later milestones.
- LangGraph's default recursion limit has changed across releases: 25 steps in older ones, 10007 (or `LANGGRAPH_DEFAULT_RECURSION_LIMIT`) in langgraph 1.2, the version installed at apply time. A run takes one step per pending task plus three fixed nodes, so the run sets its own limit instead of relying on the default: `recursion_limit = <line count of tasks.md> + 10`. The line count is an upper bound on the number of tasks, so the limit never cuts a valid run short, and a graph bug that loops stops after a bounded number of steps.
- Execution goes through a `TaskExecutor` protocol (`execute(task: PlannedTask) -> TaskResult`). Milestone 0 ships only `DryRunExecutor`, which uses `ModelRouter.planned_deployment` and never calls `complete`.
- Alternative: a plain Python loop. Rejected because the factory's later features (checkpoints, interrupts) are what LangGraph is for, and the graph shape is cheap to set up now.

### D7. CLI

`argparse` (standard library), console script `factory`, subcommand `run <tasks_md> --dry-run [--json]`. Exit codes: 0 success, 1 domain error (missing file, invalid config, invalid annotation), 2 usage error, including a missing `--dry-run`.

### D8. Python project layout

`orchestrator/` is a standalone `uv` project named `factory-orchestrator`, `src/` layout, import package `orchestrator`, `.python-version` pinned to 3.12, `uv.lock` committed. Modules: `config.py`, `router.py`, `tasks.py` (parser), `routing.py` (tier assignment), `graph.py`, `cli.py`.

- Dependencies: `litellm`, `langgraph`, `pydantic` (>=2), `pyyaml`; dev: `ruff`, `mypy`, `pytest`, `types-PyYAML`.
- `mypy --strict`. If a library ships no type information, a `[[tool.mypy.overrides]]` entry for that module only.
- Ruff rule sets: `E`, `F`, `W`, `I`, `B`, `UP`, `ANN`, `RUF`, `SIM`.

### D9. Rust package layout

Package `factory-core` in `core/` (Cargo rejects `core`: it clashes with Rust's built-in crate). Edition 2024 (needs Rust 1.85 or later). `rust-toolchain.toml` pins the exact stable version installed at apply time, with `rustfmt` and `clippy`, so the lint set does not change under us.

- `src/lib.rs`: `HealthStatus` (enum serialized as `"ok"`), `HealthResponse` (`status`, `service`, `version` from `env!("CARGO_PKG_VERSION")`), `pub fn app() -> axum::Router`, and `pub fn parse_bind_addr(value: Option<&str>) -> Result<SocketAddr, BindAddrError>`.
- `src/main.rs`: reads `CORE_BIND_ADDR`, calls `parse_bind_addr`, binds a `tokio::net::TcpListener`, runs `axum::serve`. Exits non-zero with a message on a bad address or a failed bind.
- Dependencies: `axum`, `tokio` (features `macros`, `rt-multi-thread`, `net`), `serde` (feature `derive`), `serde_json`. Dev: `tower` (feature `util`) for `oneshot`, `http-body-util` to read response bodies.
- Tests run the router in-process with `tower::ServiceExt::oneshot`; no port is bound.

### D10. Contract location

The `GET /health` contract is drafted at `contracts/core/health.openapi.yaml` in this change and promoted to `openspec/contracts/core/health.openapi.yaml` by task 2.1, following the convention in `CLAUDE.md`. OpenAPI 3.1, so the schema is plain JSON Schema 2020-12.

## Risks / Trade-offs

- [Free-tier model IDs and limits change often] → model IDs live in config, not code; task 4.2 checks them against provider docs; tests never call a provider.
- [LiteLLM or the OpenAI client retries 429 internally and hides it from the router] → `num_retries=0` and `max_retries=0` (D3); task 4.3 checks both parameters against the LiteLLM docs for the installed version.
- [A provider reports a rate limit with a status other than 429] → out of spec for Milestone 0; it propagates as a normal error and shows up in logs.
- [No cooldown: a rate-limited first deployment is tried again on every call] → one wasted request per call while the limit lasts; accepted until cooldowns enter scope.
- [LiteLLM is a large dependency with partial typing] → untyped data stays inside `ModelRouter.complete` (D1); any mypy override is scoped to `litellm` modules.
- [LangGraph's default recursion limit changes between releases (25 steps in older ones)] → computed limit (D6), a test with a 30-task file, and a test that the computed limit reaches `invoke`.
- [The OpenAPI contract and the Rust handler drift apart] → no automated contract test in Milestone 0; the Rust test asserts the exact JSON body. A schema-validation test is a candidate for Milestone 1.
- [Rust toolchain missing locally] → installing `rustup` is a prerequisite before group 1.

## Migration Plan

Greenfield: nothing to migrate. Rollback is reverting the change's commits.

## Open Questions

- Which free model IDs fill each tier. Task 4.2 picks them from provider docs at apply time; the choice changes neither the specs nor the tasks.
- Whether a later milestone honors `Retry-After` or adds cooldowns.
