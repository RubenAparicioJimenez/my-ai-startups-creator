# orchestrator

Python control plane of the factory: model routing and the LangGraph state machine that executes OpenSpec tasks.

Stack: Python 3.12+, `uv`, LangGraph, LiteLLM, Pydantic v2. The `uv` project is `factory-orchestrator`; the import package is `orchestrator` (in `src/`), and the console script is `factory`.

Run every command below from this directory.

```bash
uv sync
```

## Model routing

The router sends a chat completion to one of three tiers: `fast`, `code` and `reasoning`. Each tier is an ordered list of model deployments on free or self-hosted endpoints, called through LiteLLM.

### Configuration file

The router reads `config/models.yaml` in this directory, whatever the working directory is. Set `FACTORY_MODELS_CONFIG` to read another file instead.

Example:

```yaml
tiers:
  fast:
    - model: groq/openai/gpt-oss-20b
      api_key_env: GROQ_API_KEY
    - model: ollama/llama3.2:3b
      api_base: http://localhost:11434
  code:
    - model: openrouter/recursive/flint-v1.1:free
      api_key_env: OPENROUTER_API_KEY
      timeout_s: 120
    - model: ollama/qwen2.5-coder:7b
      api_base: http://localhost:11434
  reasoning:
    - model: openrouter/nvidia/nemotron-3-ultra-550b-a55b:free
      api_key_env: OPENROUTER_API_KEY
    - model: ollama/deepseek-r1:8b
      api_base: http://localhost:11434
```

`tiers` must hold exactly the keys `fast`, `code` and `reasoning`, each with at least one deployment. Each deployment accepts these fields:

| Field         | Required | Meaning |
|---------------|----------|---------|
| `model`       | yes      | LiteLLM model string, `<provider>/<model id>`. |
| `api_key_env` | no       | Name of the environment variable that holds the API key. Omit it for keyless endpoints such as a local Ollama. |
| `api_base`    | no       | Base URL of the endpoint. Omit it to use the provider's default. |
| `timeout_s`   | no       | Request timeout in seconds. Default `60`. |

Any other key is an error. The file never holds key values, only the names of the variables that hold them.

`config/models.yaml` is the source of truth for model IDs; its comments give the provider page each ID was checked against, and the date. Each tier ends with a local Ollama deployment, which has no rate limit. It only answers if Ollama runs on `http://localhost:11434` with that model pulled.

Check that the configuration loads:

```bash
uv run python -c "from orchestrator.config import load_models_config; load_models_config(); print('models config OK')"
```

Check another file:

```bash
FACTORY_MODELS_CONFIG=path/to/models.yaml uv run python -c "from orchestrator.config import load_models_config; load_models_config(); print('models config OK')"
```

A missing or malformed file, a missing or empty tier, or an unknown key fails with a `ConfigError` that names the file and each problem, for example `tiers.reasoning: must list at least one deployment`.

### API keys and `.env`

Keys live in `.env` in this directory. Git ignores it; `.env.example` lists the variable names.

```bash
cp .env.example .env
```

Fill in the keys you have, then load the file into any command with `uv run --env-file .env`:

```bash
uv run --env-file .env python hello.py
```

where `hello.py` holds, for example:

```python
from orchestrator.config import load_models_config
from orchestrator.router import ChatMessage, ModelRouter

router = ModelRouter(load_models_config())
completion = router.complete("fast", [ChatMessage(role="user", content="Say hi in one word.")])
print(completion.deployment.model, completion.text)
```

The router reads a key when it tries the deployment that names it, not when it loads the configuration, so commands that call no model need no keys.

### Fallback rules

For each request, the router:

1. Rejects a tier name other than `fast`, `code` or `reasoning` with an `UnknownTierError` that lists the valid names, before calling any provider.
2. Tries the tier's deployments in configured order.
3. Before calling a deployment that names `api_key_env`, checks the variable. If it is unset or empty, the request fails with a `MissingApiKeyError` naming the variable; the provider is not called and no later deployment is tried.
4. Moves to the next deployment of the same tier, without waiting, only when a deployment answers HTTP 429: a `litellm.RateLimitError`, or any LiteLLM exception whose `status_code` is 429. It logs one warning per fallback, naming the tier, the rate-limited deployment and the next deployment. It never moves to another tier.
5. Lets every other error propagate at once: authentication errors, other 4xx and 5xx answers, timeouts and connection failures, including a local Ollama that is not running.
6. Fails with a `RateLimitExhaustedError` that names the tier and lists the deployments it tried, in order, when every deployment answers HTTP 429.

A successful `Completion` holds the text and the deployment that produced it. The router passes `num_retries=0` and `max_retries=0` to LiteLLM, so neither LiteLLM nor the OpenAI client retries on its own and the fallback order stays the one in the file.

On import, the `orchestrator` package sets `LITELLM_LOCAL_MODEL_COST_MAP=True` unless it is already set, so LiteLLM uses its bundled model cost map instead of downloading it.

## Task orchestration: `factory run`

```text
factory run <tasks_md> --dry-run [--json]
```

`factory run` reads an OpenSpec `tasks.md`, assigns a tier to every tracked task and simulates the pending ones in file order. Milestone 0 supports only dry runs: no model is called and no API key is read, so the command works with every key variable unset. It still loads the models configuration, to report the model each pending task would run on.

```bash
uv run factory run --help
uv run factory run ../openspec/changes/archive/2026-12-05-m0-factory-bootstrap/tasks.md --dry-run
uv run factory run ../openspec/changes/archive/2026-12-05-m0-factory-bootstrap/tasks.md --dry-run --json
env -u GROQ_API_KEY -u OPENROUTER_API_KEY uv run factory run ../openspec/changes/archive/2026-12-05-m0-factory-bootstrap/tasks.md --dry-run --json
```

The examples use the archived Milestone 0 task list (all tasks done, so every entry is `skipped`); any OpenSpec `tasks.md` works.

### Tracked tasks

A tracked task is a line of the form `- [<marker>] <id> <description>`, where `<id>` is a dotted number such as `2.1` or `2.1.3`:

- The task is done when the marker holds only `x` or `X`, with any surrounding spaces: `[x]`, `[X]`, `[ x]`. Any other marker is pending: `[ ]`, `[~]`, `[]`.
- Its group is the text of the nearest preceding `## ` heading (level 2 only; `#` and `###` headings do not change it). A task above every `## ` heading has no group (`null` in JSON).
- Its line is the 1-based line number in the file.

Every other line is ignored: headings, prose, plain bullets such as those under `## Workflow follow-up`, checkbox lines without a dotted id (`- [ ] Archive`, `- [ ] 7 Archive`), indented checkbox lines and bullets that do not start with `- `.

### Tier assignment

Every tracked task, done or pending, gets one tier, decided in this order:

1. **Annotation.** A `[tier:<name>]` annotation anywhere in the description, where `<name>` is `fast`, `code` or `reasoning`. Case-insensitive, with an optional single space after the colon: `[tier:fast]`, `[tier: fast]`, `[TIER:Fast]`. When a description holds several annotations, the first one decides. Source `annotation`.
2. **Keyword.** The first row below with a keyword that matches a whole word of the description, case-insensitive, checking the rows top to bottom. Source `keyword`.
3. **Default.** Otherwise the tier `code`. Source `default`.

| Tier        | Keywords |
|-------------|----------|
| `reasoning` | design, architect, architecture, decide, evaluate, investigate, research, plan, trade-off |
| `code`      | implement, add, create, fix, refactor, test, tests, write, build, wire, parse |
| `fast`      | document, docs, readme, rename, format, typo, changelog |

The row order decides, not the position in the description: "Implement the parser and document it" goes to `code`, and "Document the parser [tier: reasoning]" goes to `reasoning`. A word matches only as a whole word, so "parser", "planning" and "trade-offs" match no keyword.

An annotation that names another tier, for example `- [ ] 5.2 Wire the CLI [tier:turbo]`, fails the run before any task executes, with exit code 1 and an error naming the task id, the line and the tier:

```text
factory run: error: task 5.2 on line 14 has an invalid tier annotation 'turbo'; valid tiers: fast, code, reasoning
```

This holds for done tasks too, and for an annotation with a stray space such as `[tier:  fast]`.

### Dry run

Each pending task gets status `simulated` and the model of the first deployment of its tier in the models configuration (`planned_model`). Each done task gets status `skipped` and `planned_model` `null`, and is not executed.

### Report

By default the command prints a text report: the counts, then each task under its group, in file order. With `--json` it prints exactly one JSON document on standard output: `tasks` holds one entry per tracked task, in file order, and `counts` holds the number of `simulated` and `skipped` tasks. For example, two entries from this change's task list:

```json
{
  "tasks": [
    {
      "id": "4.5",
      "group": "4. Model routing (python-builder)",
      "line": 30,
      "description": "Document the config format, the `.env` workflow (`uv run --env-file .env ...`) and the fallback rules in `orchestrator/README.md`; verify the README's example config loads with the loader.",
      "tier": "fast",
      "tier_source": "keyword",
      "planned_model": null,
      "status": "skipped"
    },
    {
      "id": "5.1",
      "group": "5. Task orchestration (python-builder)",
      "line": 34,
      "description": "Implement the `tasks.md` parser; verify tests on fixtures cover the markers `[ ]`, `[x]`, `[X]`, `[ x]`, `[~]` and `[]`, group and line number, plain bullets under `## Workflow follow-up`, checkbox lines without an id, and a missing file.",
      "tier": "code",
      "tier_source": "keyword",
      "planned_model": "openrouter/recursive/flint-v1.1:free",
      "status": "simulated"
    }
  ],
  "counts": {
    "simulated": 1,
    "skipped": 1
  }
}
```

| Field           | Meaning |
|-----------------|---------|
| `id`            | Dotted task id. |
| `group`         | Text of the nearest preceding `## ` heading, or `null`. |
| `line`          | 1-based line number. |
| `description`   | Text after the id, without trailing spaces. |
| `tier`          | `fast`, `code` or `reasoning`. |
| `tier_source`   | `annotation`, `keyword` or `default`. |
| `planned_model` | Model of the first deployment of the tier; `null` for skipped tasks. |
| `status`        | `simulated` or `skipped`. |

A file without tracked tasks gives `{"tasks": [], "counts": {"simulated": 0, "skipped": 0}}` and exit code 0.

### Exit codes

| Code | When |
|------|------|
| 0    | The run succeeded. The report is on standard output. |
| 1    | The tasks file is missing or unreadable, the models configuration is invalid, or a task has an invalid tier annotation. The error is on standard error; nothing is printed on standard output. |
| 2    | Usage error, including a missing `--dry-run`: `factory run <tasks_md>` alone stops with `only dry runs are supported` and reads nothing. |

## Definition of Done

Run from this directory:

```bash
uv run ruff check . && uv run mypy . && uv run pytest
```
