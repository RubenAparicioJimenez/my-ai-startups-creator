"""Deterministic tier assignment of tracked tasks (design D5).

Order: an explicit `[tier:<name>]` annotation in the description, then the first keyword rule
that matches a whole word of the description, then the tier `code`.
"""

import re
from collections.abc import Sequence
from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict

from orchestrator.config import Tier
from orchestrator.tasks import Task

KEYWORD_RULES: Final[tuple[tuple[Tier, tuple[str, ...]], ...]] = (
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
"""Keyword rules, checked in this order; the first rule with a whole-word match decides."""

DEFAULT_TIER: Final = Tier.CODE
"""Tier of a task with neither an annotation nor a keyword match."""

TIER_ANNOTATION: Final = re.compile(r"\[tier: ?(?P<name>[^\]]*)\]", flags=re.IGNORECASE)
"""`[tier:<name>]`, case-insensitive, with an optional single space after the colon."""

_KEYWORD_PATTERNS: Final = tuple(
    (
        tier,
        re.compile(
            r"\b(?:" + "|".join(re.escape(word) for word in words) + r")\b",
            flags=re.IGNORECASE,
        ),
    )
    for tier, words in KEYWORD_RULES
)


class TierSource(StrEnum):
    """Which rule assigned a task its tier."""

    ANNOTATION = "annotation"
    KEYWORD = "keyword"
    DEFAULT = "default"


class InvalidTierAnnotationError(ValueError):
    """A task carries a `[tier:<name>]` annotation whose name is not a tier."""

    def __init__(self, task: Task, tier: str) -> None:
        valid = ", ".join(t.value for t in Tier)
        super().__init__(
            f"task {task.id} on line {task.line} has an invalid tier annotation {tier!r}; "
            f"valid tiers: {valid}"
        )
        self.task_id = task.id
        self.line = task.line
        self.tier = tier


class PlannedTask(BaseModel):
    """A tracked task with the tier it runs on and the rule that chose it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    task: Task
    tier: Tier
    tier_source: TierSource


def assign_tier(task: Task) -> PlannedTask:
    """Assign `task` its tier: annotation, then keyword rules in order, then `code`.

    Every annotation in the description must name a tier; the first one decides. Raises
    `InvalidTierAnnotationError` naming the task id, the line and the invalid name otherwise.
    """
    names = [match["name"] for match in TIER_ANNOTATION.finditer(task.description)]
    tiers = [_annotated_tier(task, name) for name in names]
    if tiers:
        return PlannedTask(task=task, tier=tiers[0], tier_source=TierSource.ANNOTATION)
    for tier, pattern in _KEYWORD_PATTERNS:
        if pattern.search(task.description):
            return PlannedTask(task=task, tier=tier, tier_source=TierSource.KEYWORD)
    return PlannedTask(task=task, tier=DEFAULT_TIER, tier_source=TierSource.DEFAULT)


def plan_tasks(tasks: Sequence[Task]) -> list[PlannedTask]:
    """Assign a tier to every task, done ones included, in file order.

    Raises `InvalidTierAnnotationError` for the first task, in file order, with an invalid
    annotation; nothing is returned in that case.
    """
    return [assign_tier(task) for task in tasks]


def _annotated_tier(task: Task, name: str) -> Tier:
    try:
        return Tier(name.lower())
    except ValueError:
        raise InvalidTierAnnotationError(task, name) from None
