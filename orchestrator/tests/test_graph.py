"""Tests for the run graph and the dry-run executor (design D6). No model is called."""

import re
from pathlib import Path
from typing import Literal

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.types import GraphOutput

from orchestrator import graph as graph_module
from orchestrator.config import Deployment, ModelsConfig, Tier, TiersConfig
from orchestrator.graph import (
    RECURSION_LIMIT_MARGIN,
    DryRunExecutor,
    ReportCounts,
    RunGraph,
    RunState,
    TaskExecutor,
    TaskResult,
    TaskStatus,
    build_graph,
    recursion_limit,
    run_dry_run,
    run_tasks,
)
from orchestrator.router import ModelRouter
from orchestrator.routing import InvalidTierAnnotationError, PlannedTask, TierSource
from orchestrator.tasks import TasksFileError, count_lines

KEY_VARIABLES = (
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "FACTORY_TEST_FAST_KEY",
    "FACTORY_TEST_CODE_KEY",
    "FACTORY_TEST_REASONING_KEY",
)
CONFIG = ModelsConfig(
    tiers=TiersConfig(
        fast=(
            Deployment(model="groq/fast-first", api_key_env="FACTORY_TEST_FAST_KEY"),
            Deployment(model="ollama/fast-second", api_base="http://localhost:11434"),
        ),
        code=(
            Deployment(model="openrouter/code-first", api_key_env="FACTORY_TEST_CODE_KEY"),
            Deployment(model="ollama/code-second", api_base="http://localhost:11434"),
        ),
        reasoning=(
            Deployment(
                model="openrouter/reasoning-first", api_key_env="FACTORY_TEST_REASONING_KEY"
            ),
        ),
    )
)
THREE_PENDING = """\
# Tasks

## 1. Orchestration (python-builder)

- [ ] 1.1 Design the retry policy
- [ ] 1.2 Promote the contract file
- [ ] 1.3 Document the CLI
"""
THIRTY_PENDING = "## 1. Many tasks\n" + "".join(f"- [ ] 1.{n} Add step {n}\n" for n in range(1, 31))
MIXED = """\
## 1. Group one

- [x] 1.1 Add the parser
- [ ] 1.2 Design the graph
- [X] 1.3 Document the CLI

## 2. Group two

- [ x] 2.1 Wire the CLI [tier: fast]
- [ ] 2.2 Promote the contract file
- [x] 2.3 Evaluate the docs
"""


class RecordingCompletion:
    """Stands in for `litellm.completion` and records every call."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        raise AssertionError("a dry run must not call a model")


class RecordingExecutor:
    """Wraps the dry-run executor and records the id of every task it executes."""

    def __init__(self) -> None:
        self.executed: list[str] = []
        self._inner = DryRunExecutor(ModelRouter(CONFIG, completion_fn=RecordingCompletion()))

    def execute(self, task: PlannedTask) -> TaskResult:
        self.executed.append(task.task.id)
        return self._inner.execute(task)


@pytest.fixture(autouse=True)
def no_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in KEY_VARIABLES:
        monkeypatch.delenv(name, raising=False)


def write_tasks(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "tasks.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_three_pending_tasks_are_simulated_in_file_order(tmp_path: Path) -> None:
    fake = RecordingCompletion()

    report = run_dry_run(write_tasks(tmp_path, THREE_PENDING), ModelRouter(CONFIG, fake))

    group = "1. Orchestration (python-builder)"
    assert report.tasks == (
        TaskResult(
            id="1.1",
            group=group,
            line=5,
            description="Design the retry policy",
            tier=Tier.REASONING,
            tier_source=TierSource.KEYWORD,
            planned_model="openrouter/reasoning-first",
            status=TaskStatus.SIMULATED,
        ),
        TaskResult(
            id="1.2",
            group=group,
            line=6,
            description="Promote the contract file",
            tier=Tier.CODE,
            tier_source=TierSource.DEFAULT,
            planned_model="openrouter/code-first",
            status=TaskStatus.SIMULATED,
        ),
        TaskResult(
            id="1.3",
            group=group,
            line=7,
            description="Document the CLI",
            tier=Tier.FAST,
            tier_source=TierSource.KEYWORD,
            planned_model="groq/fast-first",
            status=TaskStatus.SIMULATED,
        ),
    )
    assert report.counts == ReportCounts(simulated=3, skipped=0)
    assert fake.calls == []


def test_done_task_is_skipped_and_not_executed() -> None:
    executor = RecordingExecutor()

    report = run_tasks(MIXED, executor)

    assert executor.executed == ["1.2", "2.2"]
    assert [(r.id, r.status, r.tier, r.planned_model) for r in report.tasks] == [
        ("1.1", TaskStatus.SKIPPED, Tier.CODE, None),
        ("1.2", TaskStatus.SIMULATED, Tier.REASONING, "openrouter/reasoning-first"),
        ("1.3", TaskStatus.SKIPPED, Tier.FAST, None),
        ("2.1", TaskStatus.SKIPPED, Tier.FAST, None),
        ("2.2", TaskStatus.SIMULATED, Tier.CODE, "openrouter/code-first"),
        ("2.3", TaskStatus.SKIPPED, Tier.REASONING, None),
    ]
    assert report.tasks[3].tier_source is TierSource.ANNOTATION
    assert [r.line for r in report.tasks] == [3, 4, 5, 9, 10, 11]
    assert report.counts == ReportCounts(simulated=2, skipped=4)


def test_spec_scenario_done_task_skipped(tmp_path: Path) -> None:
    text = "- [ ] 1.1 Add parser\n- [ x] 1.2 Add tests\n"

    report = run_dry_run(write_tasks(tmp_path, text), ModelRouter(CONFIG, RecordingCompletion()))

    assert [(r.id, r.status) for r in report.tasks] == [
        ("1.1", TaskStatus.SIMULATED),
        ("1.2", TaskStatus.SKIPPED),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "- [ ] 5.1 Add parser\n- [ ] 5.2 Wire the CLI [tier:turbo]\n",
        "- [ ] 5.2 Wire the CLI [tier:turbo]\n- [ ] 5.3 Add parser\n",
        "- [ ] 5.1 Add parser\n- [x] 5.2 Wire the CLI [tier:turbo]\n",
    ],
)
def test_invalid_annotation_executes_nothing(text: str) -> None:
    executor = RecordingExecutor()

    with pytest.raises(InvalidTierAnnotationError, match=r"task 5\.2 on line \d.*'turbo'"):
        run_tasks(text, executor)

    assert executor.executed == []


class SpyGraph:
    """Delegates to the real compiled graph and records the config of every `invoke`."""

    def __init__(self, graph: RunGraph) -> None:
        self.graph = graph
        self.configs: list[RunnableConfig | None] = []

    def invoke(
        self, state: RunState, config: RunnableConfig | None = None, *, version: Literal["v2"]
    ) -> GraphOutput[RunState]:
        self.configs.append(config)
        return self.graph.invoke(state, config, version=version)


def test_thirty_task_file_completes_without_recursion_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spies: list[SpyGraph] = []

    def spying_build_graph(executor: TaskExecutor) -> SpyGraph:
        spy = SpyGraph(build_graph(executor))
        spies.append(spy)
        return spy

    monkeypatch.setattr(graph_module, "build_graph", spying_build_graph)
    fake = RecordingCompletion()

    report = run_dry_run(write_tasks(tmp_path, THIRTY_PENDING), ModelRouter(CONFIG, fake))

    assert [r.id for r in report.tasks] == [f"1.{n}" for n in range(1, 31)]
    assert report.counts == ReportCounts(simulated=30, skipped=0)
    assert fake.calls == []
    (spy,) = spies
    assert spy.configs == [{"recursion_limit": 31 + RECURSION_LIMIT_MARGIN}]


def test_thirty_task_file_needs_more_than_25_steps() -> None:
    graph = build_graph(RecordingExecutor())

    with pytest.raises(GraphRecursionError):
        graph.invoke(RunState(source=THIRTY_PENDING), {"recursion_limit": 25})
    # One step per pending task plus parse_tasks, assign_tiers and build_report: 33 steps,
    # which LangGraph runs only with a limit above 33.
    with pytest.raises(GraphRecursionError):
        graph.invoke(RunState(source=THIRTY_PENDING), {"recursion_limit": 33})
    output = graph.invoke(RunState(source=THIRTY_PENDING), {"recursion_limit": 34}, version="v2")
    assert output.value.report is not None
    assert output.value.report.counts.simulated == 30


def test_recursion_limit_is_line_count_plus_margin() -> None:
    text = "# Tasks\n\n## 1. Group\n- [ ] 1.1 Add parser\n"

    assert recursion_limit(text) == count_lines(text) + RECURSION_LIMIT_MARGIN == 14
    assert recursion_limit("") == RECURSION_LIMIT_MARGIN


def test_fake_completion_function_is_never_called(tmp_path: Path) -> None:
    fake = RecordingCompletion()
    router = ModelRouter(CONFIG, completion_fn=fake)

    report = run_dry_run(write_tasks(tmp_path, MIXED), router)

    assert report.counts.simulated == 2
    assert fake.calls == []


def test_graph_runs_one_task_per_execute_step() -> None:
    graph = build_graph(RecordingExecutor())

    steps: list[str] = []
    for chunk in graph.stream(RunState(source=MIXED), stream_mode="updates"):
        assert isinstance(chunk, dict)
        steps.extend(str(node) for node in chunk)

    assert steps == ["parse_tasks", "assign_tiers", "execute_next", "execute_next", "build_report"]


def test_file_without_tracked_tasks_gives_an_empty_report() -> None:
    executor = RecordingExecutor()

    report = run_tasks("# Tasks\n\n## Workflow follow-up\n\n- Archive the change.\n", executor)

    assert report.tasks == ()
    assert report.counts == ReportCounts(simulated=0, skipped=0)
    assert executor.executed == []


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    missing = tmp_path / "missing.md"

    with pytest.raises(TasksFileError, match=re.escape(str(missing))):
        run_dry_run(missing, ModelRouter(CONFIG, RecordingCompletion()))


def test_report_json_shape() -> None:
    report = run_tasks(MIXED, RecordingExecutor())

    data = report.model_dump(mode="json")

    assert list(data) == ["tasks", "counts"]
    assert data["counts"] == {"simulated": 2, "skipped": 4}
    assert data["tasks"][0] == {
        "id": "1.1",
        "group": "1. Group one",
        "line": 3,
        "description": "Add the parser",
        "tier": "code",
        "tier_source": "keyword",
        "planned_model": None,
        "status": "skipped",
    }
