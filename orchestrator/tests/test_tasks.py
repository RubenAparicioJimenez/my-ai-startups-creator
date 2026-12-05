"""Tests for the `tasks.md` parser."""

from pathlib import Path

import pytest

from orchestrator.tasks import (
    Task,
    TasksFileError,
    count_lines,
    load_tasks,
    parse_tasks,
    read_tasks_file,
)

FIXTURES = Path(__file__).parent / "fixtures"
PARSER_FIXTURE = FIXTURES / "tasks_parser.md"
MARKERS_GROUP = "1. Markers (python-builder)"
HEALTH_GROUP = "2. Health endpoint (rust-builder)"


def test_fixture_tasks_in_file_order() -> None:
    tasks = load_tasks(PARSER_FIXTURE)

    expected = [
        ("0.1", None, 4, "A task above every group heading", False),
        ("1.1", MARKERS_GROUP, 8, "Add parser", False),
        ("1.2", MARKERS_GROUP, 9, "Add tests", True),
        ("1.3", MARKERS_GROUP, 10, "Wire the CLI", True),
        ("1.4", MARKERS_GROUP, 11, "Document the CLI", True),
        ("1.5", MARKERS_GROUP, 12, "Draft config", False),
        ("1.6", MARKERS_GROUP, 13, "Load config", False),
        ("2.1", HEALTH_GROUP, 19, "Promote the contract file", False),
        ("2.1.3", HEALTH_GROUP, 20, "Nested ids are dotted numbers too", False),
    ]
    assert tasks == [
        Task(id=id_, group=group, line=line, description=description, done=done)
        for id_, group, line, description, done in expected
    ]


def test_workflow_follow_up_lines_are_not_tasks() -> None:
    tasks = load_tasks(PARSER_FIXTURE)

    assert [task for task in tasks if task.group == "Workflow follow-up"] == []


@pytest.mark.parametrize(
    ("marker", "done"),
    [
        (" ", False),
        ("x", True),
        ("X", True),
        (" x", True),
        ("x ", True),
        ("  X  ", True),
        ("~", False),
        ("", False),
        ("xx", False),
        ("x x", False),
        ("-", False),
        ("*", False),
    ],
)
def test_marker(marker: str, done: bool) -> None:
    (task,) = parse_tasks(f"- [{marker}] 3.1 Draft config\n")

    assert task.done is done


def test_spec_scenario_pending_and_done() -> None:
    tasks = parse_tasks("- [ ] 1.1 Add parser\n- [ x] 1.2 Add tests\n")

    assert [(task.id, task.done) for task in tasks] == [("1.1", False), ("1.2", True)]


def test_spec_scenario_unmarked_tasks_are_pending() -> None:
    tasks = parse_tasks("- [~] 3.1 Draft config\n- [] 3.2 Load config\n")

    assert [(task.id, task.done) for task in tasks] == [("3.1", False), ("3.2", False)]


def test_spec_scenario_group_and_line_number() -> None:
    text = "\n".join(
        [
            "# Tasks",
            "",
            "## 1. Core scaffold (rust-builder)",
            "",
            "- [x] 1.1 Create the package",
            "- [x] 1.2 Pin the toolchain",
            "",
            "## 2. Health endpoint (rust-builder)",
            "- [ ] 2.1 Promote the contract file",
        ]
    )

    task = parse_tasks(text)[-1]

    assert (task.id, task.group, task.line) == ("2.1", "2. Health endpoint (rust-builder)", 9)


@pytest.mark.parametrize(
    "line",
    [
        "- Archive the change after review.",
        "- [ ] Checkbox line without an id",
        "- [ ] 7 Checkbox line with an undotted number",
        "- [ ] 1. Checkbox line with a trailing dot",
        "- [x] v1.2 Checkbox line whose id is not a number",
        "- [ ] 1.1",
        "- [ ] 1.1   ",
        "  - [ ] 9.1 Indented checkbox line",
        "* [ ] 9.2 Other bullet character",
        "-[ ] 9.3 No space after the dash",
        "- [ ]9.4 No space after the marker",
        "## 9.5 Heading",
        "Prose that mentions - [ ] 9.6 in the middle of a line.",
    ],
)
def test_untracked_lines(line: str) -> None:
    assert parse_tasks(f"## Group\n{line}\n") == []


def test_level_one_and_three_headings_do_not_change_the_group() -> None:
    text = "## Group A\n# Title\n### Subsection\n- [ ] 1.1 Add parser\n"

    (task,) = parse_tasks(text)

    assert task.group == "Group A"


def test_crlf_line_endings() -> None:
    text = "## Group A  \r\n\r\n- [x] 1.1 Add parser  \r\n"

    assert parse_tasks(text) == [
        Task(id="1.1", group="Group A", line=3, description="Add parser", done=True)
    ]


def test_description_keeps_inner_text_and_drops_trailing_whitespace() -> None:
    (task,) = parse_tasks("- [ ] 4.1 Document the router config [tier: reasoning]   \n")

    assert task.description == "Document the router config [tier: reasoning]"


def test_text_without_tracked_tasks() -> None:
    assert parse_tasks("# Tasks\n\nNothing to do yet.\n") == []
    assert parse_tasks("") == []


@pytest.mark.parametrize(
    ("text", "lines"),
    [("", 0), ("one", 1), ("one\n", 1), ("one\ntwo", 2), ("one\r\ntwo\r\n", 2), ("\n\n", 2)],
)
def test_count_lines(text: str, lines: int) -> None:
    assert count_lines(text) == lines


def test_count_lines_matches_the_fixture() -> None:
    text = PARSER_FIXTURE.read_text(encoding="utf-8")

    assert count_lines(text) == 30


def test_missing_file_names_the_path(tmp_path: Path) -> None:
    missing = tmp_path / "nowhere" / "tasks.md"

    with pytest.raises(TasksFileError, match="tasks file not found") as exc_info:
        load_tasks(missing)

    assert str(missing) in str(exc_info.value)
    assert exc_info.value.path == missing


def test_directory_is_an_error_naming_the_path(tmp_path: Path) -> None:
    with pytest.raises(TasksFileError, match="cannot read tasks file") as exc_info:
        read_tasks_file(tmp_path)

    assert str(tmp_path) in str(exc_info.value)


def test_non_utf8_file_is_an_error_naming_the_path(tmp_path: Path) -> None:
    path = tmp_path / "tasks.md"
    path.write_bytes(b"- [ ] 1.1 Caf\xe9\n")

    with pytest.raises(TasksFileError, match="not valid UTF-8") as exc_info:
        read_tasks_file(path)

    assert str(path) in str(exc_info.value)
