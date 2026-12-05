"""LangGraph state machine that plans and executes the tracked tasks of a `tasks.md` (design D6).

```
START -> parse_tasks -> assign_tiers -> [has pending?] -> execute_next -> [has pending?] ...
      -> build_report -> END
```

`assign_tiers` plans every task before any execution, so an invalid tier annotation fails the
run with nothing executed. `execute_next` executes one pending task per step through a
`TaskExecutor`; done tasks are never executed and get status `skipped` in the report.
"""

from enum import StrEnum
from pathlib import Path
from typing import Final, Literal, Protocol, Self, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ConfigDict

from orchestrator.config import Tier
from orchestrator.router import ModelRouter
from orchestrator.routing import PlannedTask, TierSource, plan_tasks
from orchestrator.tasks import Task, count_lines, parse_tasks, read_tasks_file

RECURSION_LIMIT_MARGIN: Final = 10
"""Steps added to the line count of the file to get the LangGraph recursion limit."""


class TaskStatus(StrEnum):
    """Outcome of one tracked task in a run."""

    SIMULATED = "simulated"
    SKIPPED = "skipped"


class TaskResult(BaseModel):
    """Outcome of one tracked task; also one entry of the JSON report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    group: str | None
    line: int
    description: str
    tier: Tier
    tier_source: TierSource
    planned_model: str | None
    """Model of the first deployment of the task's tier; `None` for skipped tasks."""
    status: TaskStatus

    @classmethod
    def of(cls, planned: PlannedTask, status: TaskStatus, planned_model: str | None) -> Self:
        """Build the result of `planned` with `status` and `planned_model`."""
        task = planned.task
        return cls(
            id=task.id,
            group=task.group,
            line=task.line,
            description=task.description,
            tier=planned.tier,
            tier_source=planned.tier_source,
            planned_model=planned_model,
            status=status,
        )


class ReportCounts(BaseModel):
    """Number of tasks per status."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    simulated: int
    skipped: int


class RunReport(BaseModel):
    """Report of a run: one result per tracked task, in file order, and the counts."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tasks: tuple[TaskResult, ...]
    counts: ReportCounts


class TaskExecutor(Protocol):
    """Executes one planned, pending task."""

    def execute(self, task: PlannedTask) -> TaskResult: ...


class DryRunExecutor:
    """Simulates a task: reports the model it would run on and calls no model."""

    def __init__(self, router: ModelRouter) -> None:
        self._router = router

    def execute(self, task: PlannedTask) -> TaskResult:
        """Return a `simulated` result with the first deployment's model of the task's tier."""
        deployment = self._router.planned_deployment(task.tier)
        return TaskResult.of(task, TaskStatus.SIMULATED, deployment.model)


class RunState(BaseModel):
    """State of the graph. `source` is the input; the nodes fill in the other fields."""

    model_config = ConfigDict(extra="forbid")

    source: str
    """Text of the `tasks.md` file."""

    tasks: tuple[Task, ...] = ()
    """Tracked tasks, in file order (set by `parse_tasks`)."""

    plan: tuple[PlannedTask, ...] = ()
    """Every tracked task with its tier, in file order (set by `assign_tiers`)."""

    cursor: int = 0
    """Index in `plan` from which `execute_next` looks for the next pending task."""

    results: tuple[TaskResult, ...] = ()
    """Results of the executed (pending) tasks, in file order."""

    report: RunReport | None = None
    """The run report (set by `build_report`)."""


class _StateUpdate(TypedDict, total=False):
    tasks: tuple[Task, ...]
    plan: tuple[PlannedTask, ...]
    cursor: int
    results: tuple[TaskResult, ...]
    report: RunReport


type RunGraph = CompiledStateGraph[RunState, None, RunState, RunState]


def build_graph(executor: TaskExecutor) -> RunGraph:
    """Build the run graph; `execute_next` runs pending tasks through `executor`."""

    def execute_next(state: RunState) -> _StateUpdate:
        index = _next_pending(state)
        if index is None:
            raise RuntimeError("execute_next ran with no pending task left")
        result = executor.execute(state.plan[index])
        return {"results": (*state.results, result), "cursor": index + 1}

    graph = StateGraph(RunState)
    graph.add_node("parse_tasks", _parse_tasks)
    graph.add_node("assign_tiers", _assign_tiers)
    graph.add_node("execute_next", execute_next)
    graph.add_node("build_report", _build_report)
    graph.add_edge(START, "parse_tasks")
    graph.add_edge("parse_tasks", "assign_tiers")
    graph.add_conditional_edges("assign_tiers", _after_step, ["execute_next", "build_report"])
    graph.add_conditional_edges("execute_next", _after_step, ["execute_next", "build_report"])
    graph.add_edge("build_report", END)
    return graph.compile()


def recursion_limit(source: str) -> int:
    """Return the LangGraph recursion limit for a run on `source`: line count plus a margin.

    A run takes one step per pending task plus three fixed steps. The limit is set per run
    (design D6) instead of relying on LangGraph's default, which has changed across releases
    (25 steps in older ones; 10007, or `LANGGRAPH_DEFAULT_RECURSION_LIMIT`, in 1.2). The
    line count is an upper bound on the number of tasks, so this limit never cuts a valid
    run short, and a graph bug that loops stops after a bounded number of steps.
    """
    return count_lines(source) + RECURSION_LIMIT_MARGIN


def run_tasks(source: str, executor: TaskExecutor) -> RunReport:
    """Run the graph on the text of a `tasks.md` and return the report.

    Raises `InvalidTierAnnotationError` before any task is executed when a task carries an
    invalid tier annotation.
    """
    output = build_graph(executor).invoke(
        RunState(source=source),
        {"recursion_limit": recursion_limit(source)},
        version="v2",
    )
    report = output.value.report
    if report is None:
        raise RuntimeError("the run graph ended without a report")
    return report


def run_dry_run(path: Path, router: ModelRouter) -> RunReport:
    """Dry-run the `tasks.md` at `path`: plan every task and simulate the pending ones.

    No model is called and no API key is read. Raises `TasksFileError` when the file cannot
    be read and `InvalidTierAnnotationError` when a task carries an invalid tier annotation.
    """
    return run_tasks(read_tasks_file(path), DryRunExecutor(router))


def _parse_tasks(state: RunState) -> _StateUpdate:
    return {"tasks": tuple(parse_tasks(state.source))}


def _assign_tiers(state: RunState) -> _StateUpdate:
    return {"plan": tuple(plan_tasks(state.tasks))}


def _next_pending(state: RunState) -> int | None:
    for index in range(state.cursor, len(state.plan)):
        if not state.plan[index].task.done:
            return index
    return None


def _after_step(state: RunState) -> Literal["execute_next", "build_report"]:
    return "build_report" if _next_pending(state) is None else "execute_next"


def _build_report(state: RunState) -> _StateUpdate:
    executed = {result.line: result for result in state.results}
    results = tuple(
        TaskResult.of(planned, TaskStatus.SKIPPED, None)
        if planned.task.done
        else executed[planned.task.line]
        for planned in state.plan
    )
    counts = ReportCounts(
        simulated=sum(result.status is TaskStatus.SIMULATED for result in results),
        skipped=sum(result.status is TaskStatus.SKIPPED for result in results),
    )
    return {"report": RunReport(tasks=results, counts=counts)}
