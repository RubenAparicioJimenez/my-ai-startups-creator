# Tasks

Prerequisite: a Rust toolchain installed with `rustup` before group 1 starts.

## 1. Core scaffold (rust-builder)

- [ ] 1.1 Create the `factory-core` package in `core/` with edition 2024, `rust-version = "1.85"`, a library target and a binary target; verify `cargo build` succeeds.
- [ ] 1.2 Add `core/rust-toolchain.toml` pinning the installed stable version with the `rustfmt` and `clippy` components; verify `rustup show` inside `core/` reports the pinned version.
- [ ] 1.3 Add the dependencies and dev-dependencies listed in design D9; verify `cargo fmt --check && cargo clippy -- -D warnings && cargo test` passes.

## 2. Health endpoint (rust-builder)

- [ ] 2.1 Promote `contracts/core/health.openapi.yaml` from this change to `openspec/contracts/core/health.openapi.yaml`; verify `diff` between the two files prints nothing.
- [ ] 2.2 Implement `HealthStatus`, `HealthResponse` and `GET /health` in the library router; verify an in-process test asserts status 200, content type `application/json` and the JSON body `{"status":"ok","service":"factory-core","version":<CARGO_PKG_VERSION>}`.
- [ ] 2.3 Add tests for `POST /health` (405) and `GET /does-not-exist` (404); verify `cargo test` passes.
- [ ] 2.4 Implement `parse_bind_addr` and the binary's startup (default `127.0.0.1:8080`; non-zero exit and an error naming `CORE_BIND_ADDR` on an invalid value); verify unit tests for unset, valid and invalid values, and that `curl -s 127.0.0.1:8080/health` against `cargo run` returns the payload.
- [ ] 2.5 Document the build, run and test commands in `core/README.md`; verify each documented command runs as written and `cargo fmt --check && cargo clippy -- -D warnings && cargo test` passes.

## 3. Orchestrator scaffold (python-builder)

- [ ] 3.1 Create the `factory-orchestrator` uv project in `orchestrator/` (src layout, package `orchestrator`, `.python-version` set to 3.12, console script `factory`); verify `uv run factory --help` exits 0.
- [ ] 3.2 Add the dependencies, dev dependencies, ruff rule sets and mypy strict settings from design D8, plus one smoke test (pytest exits with code 5 when it collects no tests); verify `uv run ruff check . && uv run mypy . && uv run pytest` passes.

## 4. Model routing (python-builder)

- [ ] 4.1 Implement the config models and loader from design D4, with the `FACTORY_MODELS_CONFIG` override; verify tests: a valid file loads; a missing file, malformed YAML, a missing tier, an empty tier and an unknown key each raise an error that names the problem.
- [ ] 4.2 Write `orchestrator/config/models.yaml` with free or self-hosted deployments for each tier, checking every model ID against the provider's docs, and `orchestrator/.env.example` with the key variable names; verify a test loads the shipped file.
- [ ] 4.3 Implement `ModelRouter.complete` and `ModelRouter.planned_deployment` (design D1, D3) with an injected completion function, after checking `num_retries` and `max_retries` against the LiteLLM docs for the installed version; verify tests with a fake completion function cover: first deployment succeeds; 429 then success; an `APIError` with status 429 then success; all deployments 429 (exhaustion error lists them in order); 401 with no fallback; missing key variable; keyless deployment; unknown tier.
- [ ] 4.4 Add the fallback warning log and the served deployment on `Completion`; verify a `caplog` test checks that the log entry names the tier and both deployments.
- [ ] 4.5 Document the config format, the `.env` workflow (`uv run --env-file .env ...`) and the fallback rules in `orchestrator/README.md`; verify the README's example config loads with the loader.

## 5. Task orchestration (python-builder)

- [ ] 5.1 Implement the `tasks.md` parser; verify tests on fixtures cover the markers `[ ]`, `[x]`, `[X]`, `[ x]`, `[~]` and `[]`, group and line number, plain bullets under `## Workflow follow-up`, checkbox lines without an id, and a missing file.
- [ ] 5.2 Implement tier assignment from design D5; verify table-driven tests for annotations (with and without the space, mixed case), each keyword tier, the order reasoning before code before fast, the default tier, and an unknown annotation error naming the task id, line and tier.
- [ ] 5.3 Build the LangGraph graph with `DryRunExecutor` from design D6; verify tests: three pending tasks give three `simulated` results in file order with tier and planned model; a done task gives `skipped`; an invalid annotation executes nothing; a 30-task file completes without a recursion error; the fake completion function is never called.
- [ ] 5.4 Implement `factory run <tasks_md> --dry-run [--json]` from design D7; verify tests: JSON output parses and holds every field the spec lists; human output lists each task; a missing `--dry-run` exits 2; a missing file, an invalid config and an invalid annotation exit 1; a file without tracked tasks exits 0.
- [ ] 5.5 Document the CLI and the tier annotation syntax in `orchestrator/README.md`; verify each documented command runs as written.

## 6. Integration checks (python-builder)

- [ ] 6.1 From `orchestrator/`, run `env -u GROQ_API_KEY -u OPENROUTER_API_KEY uv run factory run ../openspec/changes/m0-factory-bootstrap/tasks.md --dry-run --json`; verify exit code 0 and one entry per tracked task in this file.
- [ ] 6.2 Run `openspec validate m0-factory-bootstrap --strict` from the repository root and `uv run ruff check . && uv run mypy . && uv run pytest` from `orchestrator/`; verify both pass.

## Workflow follow-up

- Archive the change with `/openspec-archive-change` after the user reviews the implementation.
- Check that `openspec/specs/` then holds `model-routing`, `task-orchestration` and `service-health`.
