"""Parser of OpenSpec `tasks.md` checklists.

A tracked task is a line of the form `- [<marker>] <id> <description>`, where `<id>` is a
dotted number such as `2.1`. The marker means done when it holds only `x` or `X`, with any
surrounding spaces; any other marker, including `[ ]`, `[~]` and `[]`, means pending. Every
other line is ignored. Each task records the nearest preceding `## ` heading as its group and
its 1-based line number.
"""

import re
from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, Field

TASK_LINE: Final = re.compile(
    r"- \[(?P<marker>[^\]]*)\] (?P<id>\d+(?:\.\d+)+)[ \t]+(?P<description>\S.*)"
)
"""A tracked task line, matched against the whole line."""

GROUP_PREFIX: Final = "## "
"""Prefix of a level-2 heading, which starts a group. `#` and `###` headings do not."""

DONE_MARKERS: Final = frozenset({"x", "X"})


class TasksFileError(Exception):
    """The tasks file is missing or cannot be read."""

    def __init__(self, message: str, path: Path) -> None:
        super().__init__(message)
        self.path = path


class Task(BaseModel):
    """One tracked task of a `tasks.md` file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^\d+(\.\d+)+$")]
    """Dotted number, for example `2.1`."""

    group: str | None
    """Text of the nearest preceding `## ` heading; `None` when no such heading precedes it."""

    line: Annotated[int, Field(ge=1)]
    """1-based line number in the file."""

    description: Annotated[str, Field(min_length=1)]
    """Text after the id, without trailing whitespace."""

    done: bool
    """`True` when the marker holds only `x` or `X`, with any surrounding spaces."""


def read_tasks_file(path: Path) -> str:
    """Return the text of the tasks file at `path`.

    Raises `TasksFileError` naming the path when the file is missing, unreadable or not UTF-8.
    """
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise TasksFileError(f"tasks file not found: {path}", path) from exc
    except UnicodeDecodeError as exc:
        raise TasksFileError(f"tasks file {path} is not valid UTF-8: {exc.reason}", path) from exc
    except OSError as exc:
        raise TasksFileError(f"cannot read tasks file {path}: {exc.strerror}", path) from exc


def split_lines(text: str) -> list[str]:
    """Split `text` into lines the way an editor numbers them.

    Only `\\n` ends a line; a trailing `\\r` is dropped, so CRLF files number the same. A final
    newline does not start an extra empty line.
    """
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def count_lines(text: str) -> int:
    """Return the number of lines in `text`, an upper bound on its number of tracked tasks."""
    return len(split_lines(text))


def parse_tasks(text: str) -> list[Task]:
    """Return the tracked tasks of a `tasks.md` text, in file order."""
    tasks: list[Task] = []
    group: str | None = None
    for number, line in enumerate(split_lines(text), start=1):
        if line.startswith(GROUP_PREFIX):
            group = line.removeprefix(GROUP_PREFIX).strip()
            continue
        match = TASK_LINE.fullmatch(line)
        if match is None:
            continue
        tasks.append(
            Task(
                id=match["id"],
                group=group,
                line=number,
                description=match["description"].rstrip(),
                done=match["marker"].strip(" ") in DONE_MARKERS,
            )
        )
    return tasks


def load_tasks(path: Path) -> list[Task]:
    """Read and parse the tasks file at `path`. Raises `TasksFileError` when it cannot be read."""
    return parse_tasks(read_tasks_file(path))
