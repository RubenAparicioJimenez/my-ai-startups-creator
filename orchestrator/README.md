# orchestrator

Python control plane of the factory: model routing and the LangGraph state machine that executes OpenSpec tasks.

Stack: Python 3.12+, `uv`, LangGraph, LiteLLM, Pydantic v2.

Status: not scaffolded. The `uv` project, its dependencies and its code are created by the tasks of the OpenSpec change `m0-factory-bootstrap` once that change is approved (see `openspec/changes/m0-factory-bootstrap/tasks.md`).

Definition of Done, run from this directory:

```bash
uv run ruff check . && uv run mypy . && uv run pytest
```
