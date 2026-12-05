# Proposal: Milestone 0, factory bootstrap

## Why

The repository has a constitution, subagents and an OpenSpec layout, but no code that proves the two toolchains work or that the factory can read its own task lists. Every later milestone depends on three things: a way to call LLMs on free endpoints that survives rate limits, a state machine that walks an OpenSpec `tasks.md`, and a Rust service that builds, lints and tests cleanly. Milestone 0 delivers the smallest version of each.

## What Changes

- **orchestrator/**: new `uv` project `factory-orchestrator`.
  - A model router with three tiers (`fast`, `code`, `reasoning`). Each tier is an ordered list of model deployments on free or self-hosted endpoints, read from a YAML file. When a deployment answers HTTP 429, the router moves to the next deployment of the same tier.
  - A LangGraph state machine that parses an OpenSpec `tasks.md`, assigns each pending task a tier, and runs a dry-run execution: no model is called, no API key is needed, and the run produces a report of what would run on which model.
  - A CLI entry point: `factory run <tasks.md> --dry-run [--json]`.
- **core/**: new Cargo package `factory-core` (Cargo rejects the name `core`) with an Axum service exposing `GET /health`, which returns a typed JSON status payload.
- **openspec/contracts/core/health.openapi.yaml**: OpenAPI 3.1 contract for `GET /health`, drafted in this change under `contracts/` and promoted by a task.

Out of scope: real (non-dry-run) task execution, calls from the orchestrator to `core/`, the `data/` pod, CI pipelines, containers and deployment.

## Capabilities

### New Capabilities

- `model-routing`: tiered selection of LLM deployments and fallback across deployments on HTTP 429.
- `task-orchestration`: turning an OpenSpec `tasks.md` into an ordered plan, assigning tiers, and executing tasks (dry run only in this change).
- `service-health`: the liveness endpoint of the `core/` service and its bind configuration.

### Modified Capabilities

None. `openspec/specs/` is empty.

## Impact

- New code in `orchestrator/` and `core/`; `data/` is untouched.
- New dependencies. Python: `litellm`, `langgraph`, `pydantic`, `pyyaml`; dev: `ruff`, `mypy`, `pytest`, `types-PyYAML`. Rust: `axum`, `tokio`, `serde`, `serde_json`; dev: `tower`, `http-body-util`.
- New contract file `openspec/contracts/core/health.openapi.yaml`.
- Local prerequisites: a Rust toolchain (`rustup`, not installed on the machine as of 2026-12-05) and Python 3.12 through `uv`. Running the router against real endpoints needs free-tier API keys or a local Ollama; the dry run and the tests need neither.
