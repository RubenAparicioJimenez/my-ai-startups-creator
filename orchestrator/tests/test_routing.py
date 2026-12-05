"""Tests for tier assignment (design D5)."""

import pytest

from orchestrator.config import Tier
from orchestrator.routing import (
    DEFAULT_TIER,
    KEYWORD_RULES,
    InvalidTierAnnotationError,
    PlannedTask,
    TierSource,
    assign_tier,
    plan_tasks,
)
from orchestrator.tasks import Task, parse_tasks


def task(description: str, *, id_: str = "4.1", line: int = 7, done: bool = False) -> Task:
    return Task(id=id_, group="4. Group", line=line, description=description, done=done)


def tier_of(description: str) -> tuple[Tier, TierSource]:
    planned = assign_tier(task(description))
    return planned.tier, planned.tier_source


def test_keyword_table_matches_design_d5() -> None:
    assert KEYWORD_RULES == (
        (
            Tier.REASONING,
            (
                "design",
                "architect",
                "architecture",
                "decide",
                "evaluate",
                "investigate",
                "research",
                "plan",
                "trade-off",
            ),
        ),
        (
            Tier.CODE,
            (
                "implement",
                "add",
                "create",
                "fix",
                "refactor",
                "test",
                "tests",
                "write",
                "build",
                "wire",
                "parse",
            ),
        ),
        (Tier.FAST, ("document", "docs", "readme", "rename", "format", "typo", "changelog")),
    )
    assert DEFAULT_TIER is Tier.CODE


@pytest.mark.parametrize(
    ("description", "tier"),
    [
        ("Document the router config [tier: reasoning]", Tier.REASONING),
        ("Document the router config [tier:reasoning]", Tier.REASONING),
        ("Design the router [tier:fast]", Tier.FAST),
        ("Design the router [tier: fast]", Tier.FAST),
        ("Promote the contract file [tier:code]", Tier.CODE),
        ("Promote the contract file [TIER:CODE]", Tier.CODE),
        ("Promote the contract file [Tier: Reasoning]", Tier.REASONING),
        ("Promote the contract file [tIeR:fAsT]", Tier.FAST),
        ("[tier:fast] Annotation at the start", Tier.FAST),
        ("Annotation [tier: reasoning] in the middle", Tier.REASONING),
        ("Two annotations [tier:fast] [tier:reasoning]: the first decides", Tier.FAST),
    ],
)
def test_annotation(description: str, tier: Tier) -> None:
    assert tier_of(description) == (tier, TierSource.ANNOTATION)


@pytest.mark.parametrize(
    ("tier", "word"),
    [(tier, word) for tier, words in KEYWORD_RULES for word in words],
)
def test_each_keyword(tier: Tier, word: str) -> None:
    assert tier_of(f"Then {word} it") == (tier, TierSource.KEYWORD)
    assert tier_of(f"{word.upper()} it") == (tier, TierSource.KEYWORD)
    assert tier_of(f"{word.capitalize()}: the end.") == (tier, TierSource.KEYWORD)


@pytest.mark.parametrize(
    ("description", "tier"),
    [
        ("Decide the retry policy", Tier.REASONING),
        ("Implement the parser and document it", Tier.CODE),
        ("Document the parser and implement it", Tier.CODE),
        ("Write the docs, then plan the release", Tier.REASONING),
        ("Fix the typo in the trade-off section", Tier.REASONING),
        ("Rename the module and add tests", Tier.CODE),
        ("Update the `README` and the changelog", Tier.FAST),
        ("Wire `parse_tasks` into the graph", Tier.CODE),
    ],
)
def test_rule_order_reasoning_then_code_then_fast(description: str, tier: Tier) -> None:
    assert tier_of(description) == (tier, TierSource.KEYWORD)


@pytest.mark.parametrize(
    "description",
    [
        "Promote the contract file",
        "Planning the address of the designer",
        "Readmes, formatting and documentation",
        "Weigh the trade-offs",
        "Rebuilding and retesting",
        "Run plan_tasks and add_node",
        "tier: reasoning without brackets",
        "[tier reasoning] without a colon",
    ],
)
def test_default_tier(description: str) -> None:
    assert tier_of(description) == (Tier.CODE, TierSource.DEFAULT)


def test_spec_scenario_default_tier() -> None:
    (planned,) = plan_tasks(parse_tasks("- [ ] 4.3 Promote the contract file\n"))

    assert planned == PlannedTask(
        task=Task(
            id="4.3", group=None, line=1, description="Promote the contract file", done=False
        ),
        tier=Tier.CODE,
        tier_source=TierSource.DEFAULT,
    )


@pytest.mark.parametrize(
    ("description", "bad_tier"),
    [
        ("Wire the CLI [tier:turbo]", "turbo"),
        ("Wire the CLI [tier: turbo]", "turbo"),
        ("Wire the CLI [TIER:Turbo]", "Turbo"),
        ("Wire the CLI [tier:]", ""),
        ("Wire the CLI [tier:  fast]", " fast"),
        ("Wire the CLI [tier:fast ]", "fast "),
        ("Wire the CLI [tier:fast] [tier:slow]", "slow"),
    ],
)
def test_unknown_annotation(description: str, bad_tier: str) -> None:
    with pytest.raises(InvalidTierAnnotationError) as exc_info:
        assign_tier(task(description, id_="5.2", line=14))

    error = exc_info.value
    assert (error.task_id, error.line, error.tier) == ("5.2", 14, bad_tier)
    assert "task 5.2" in str(error)
    assert "line 14" in str(error)
    assert repr(bad_tier) in str(error)
    assert "fast, code, reasoning" in str(error)


def test_spec_scenario_unknown_tier_annotation() -> None:
    lines = ["# Tasks", "", "## 5. CLI (python-builder)", ""] + [""] * 9
    lines.append("- [ ] 5.2 Wire the CLI [tier:turbo]")
    tasks = parse_tasks("\n".join(lines))

    with pytest.raises(InvalidTierAnnotationError, match=r"task 5\.2 on line 14.*'turbo'"):
        plan_tasks(tasks)


def test_every_task_gets_a_tier_done_ones_included() -> None:
    tasks = parse_tasks(
        "## Group\n"
        "- [x] 1.1 Design the router\n"
        "- [ ] 1.2 Add tests\n"
        "- [x] 1.3 Promote the contract [tier: fast]\n"
        "- [ ] 1.4 Promote the contract\n"
    )

    plan = plan_tasks(tasks)

    assert [(p.task.id, p.tier, p.tier_source) for p in plan] == [
        ("1.1", Tier.REASONING, TierSource.KEYWORD),
        ("1.2", Tier.CODE, TierSource.KEYWORD),
        ("1.3", Tier.FAST, TierSource.ANNOTATION),
        ("1.4", Tier.CODE, TierSource.DEFAULT),
    ]
    assert [p.task for p in plan] == tasks


def test_invalid_annotation_on_a_done_task_fails_the_plan() -> None:
    tasks = parse_tasks("- [ ] 1.1 Add tests\n- [x] 1.2 Add docs [tier:slow]\n")

    with pytest.raises(InvalidTierAnnotationError, match=r"task 1\.2 on line 2"):
        plan_tasks(tasks)
