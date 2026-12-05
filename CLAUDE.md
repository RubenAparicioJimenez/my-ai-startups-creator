# my-ai-startups-creator

A multi-agent software factory that builds startups end to end with Spec-Driven Development (OpenSpec), Python and Rust. This file is the project constitution: every agent, human or AI, follows it.

## Architecture

| Directory       | Role                                              | Stack                                         |
|-----------------|---------------------------------------------------|-----------------------------------------------|
| `orchestrator/` | Control plane: model routing, agent state machine | Python 3.12+, `uv`, LangGraph, LiteLLM, Pydantic v2 |
| `core/`         | Services                                          | Rust (edition 2021 or later), Axum, Tokio     |
| `data/`         | Data pod (not started)                            | Python, `uv`, DuckDB, dbt                      |
| `openspec/`     | Specs, changes and contracts                      | OpenSpec (`spec-driven` schema)               |
| `.claude/agents/` | Subagent definitions                            | Markdown                                      |

Components talk to each other only through contracts stored in `openspec/contracts/<component>/`: OpenAPI 3.1 for HTTP APIs, JSON Schema for files and messages. No component imports another component's code or reads its internal files.

A change that adds or modifies a contract drafts it at `openspec/changes/<change-id>/contracts/<same relative path>`. A task of that change promotes the draft to `openspec/contracts/`. Builders implement against the promoted contract, never against a draft.

## Language policy

Everything in the repository is written in English: code, comments, identifiers, specs, contracts, commit messages, PR descriptions and agent prompts.

## Coding standards

### Boring, pragmatic Rust

- Readability and fast compilation come before cleverness and zero-cost abstractions.
- Prefer `.clone()` and `Arc<T>` (or `Arc<Mutex<T>>`) over explicit lifetimes. If the borrow checker rejects a design twice, clone or wrap in `Arc` instead of adding lifetime parameters.
- Concrete types before generics; add a generic or a trait only when a second concrete use exists.
- No `unsafe`. No custom macros. No `unwrap()` or `expect()` outside tests and startup code in `main`.
- Every new crate dependency is justified in the change's `design.md`.

### Strict Python

- Full type annotations on every function, method and module-level variable.
- No `Any`. Where a third-party library returns untyped data, convert it to a Pydantic model or a typed dataclass at the boundary and keep the untyped value inside that one function.
- `# type: ignore` only with a specific error code and a comment that says why.
- Pydantic v2 APIs only (`model_config`, `field_validator`, `model_validate`); no v1 compatibility layer.
- `uv` is the only package manager. Never call `pip` directly.
- `ruff` and `mypy` (strict) are configured per project in `pyproject.toml`.

### Tests

- Tests never call real model endpoints or the network. LLM calls are mocked at the LiteLLM boundary.

## Definition of Done

A task is done only when its component's checks pass locally, run from that component's directory:

- Rust (`core/`): `cargo fmt --check && cargo clippy -- -D warnings && cargo test`
- Python (`orchestrator/`, `data/`): `uv run ruff check . && uv run mypy . && uv run pytest`

A failing check means the task stays open. Do not mark it `[x]` in `tasks.md`, and do not weaken a lint, a type check or a test to make a check pass.

## Workflow

1. **Propose.** The `cto-architect` subagent turns an idea into an OpenSpec change under `openspec/changes/<change-id>/`: `proposal.md`, `specs/`, `design.md`, `tasks.md` and any contract drafts.
2. **Review.** The user reads and approves the change. Run `openspec validate <change-id> --strict` before asking for approval.
3. **Clear context.** Before implementation starts, remind the user to run `/clear`, so design reasoning does not leak into implementation.
4. **Apply.** `rust-builder` implements tasks in `core/`; `python-builder` implements tasks in `orchestrator/` and `data/`. One task at a time, Definition of Done after each one, then the task's box is checked.
5. **Archive.** After all tasks are done and reviewed, archive the change so its spec deltas merge into `openspec/specs/`.

Rules:

- Never write production code without an approved change in `openspec/`. If no change covers the work, stop and propose one.
- Always remind the user to `/clear` the context between design (`propose`) and implementation (`apply`).
- When a spec is ambiguous or contradicts the code, stop and ask. Do not improvise behavior that the spec does not state.
