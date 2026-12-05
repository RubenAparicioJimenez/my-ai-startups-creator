"""The examples in README.md must match the code: config, report shape and keyword table."""

import re
from pathlib import Path

from orchestrator.config import PROJECT_DIR, Tier, load_models_config
from orchestrator.graph import RunReport, TaskStatus
from orchestrator.routing import KEYWORD_RULES

README_PATH = PROJECT_DIR / "README.md"
YAML_BLOCK = re.compile(r"^```yaml\n(.*?)^```$", flags=re.MULTILINE | re.DOTALL)


def test_readme_example_config_loads(tmp_path: Path) -> None:
    blocks = YAML_BLOCK.findall(README_PATH.read_text(encoding="utf-8"))
    assert len(blocks) == 1, "README.md should hold exactly one yaml block: the example config"

    path = tmp_path / "models.yaml"
    path.write_text(blocks[0], encoding="utf-8")
    config = load_models_config(path)

    for tier in Tier:
        assert config.deployments(tier)[-1].api_key_env is None
    assert config.deployments(Tier.CODE)[0].timeout_s == 120


JSON_BLOCK = re.compile(r"^```json\n(.*?)^```$", flags=re.MULTILINE | re.DOTALL)
KEYWORD_ROW = re.compile(
    r"^\| `(?P<tier>[a-z]+)` +\| (?P<words>[a-z, -]+?) *\|$", flags=re.MULTILINE
)


def test_readme_example_report_matches_the_report_model() -> None:
    blocks = JSON_BLOCK.findall(README_PATH.read_text(encoding="utf-8"))
    assert len(blocks) == 1, "README.md should hold exactly one json block: the example report"

    report = RunReport.model_validate_json(blocks[0])

    assert report.counts.simulated == sum(t.status is TaskStatus.SIMULATED for t in report.tasks)
    assert report.counts.skipped == sum(t.status is TaskStatus.SKIPPED for t in report.tasks)
    assert all((t.planned_model is None) == (t.status is TaskStatus.SKIPPED) for t in report.tasks)


def test_readme_keyword_table_matches_the_rules() -> None:
    rows = KEYWORD_ROW.findall(README_PATH.read_text(encoding="utf-8"))

    documented = tuple((Tier(tier), tuple(words.split(", "))) for tier, words in rows)
    assert documented == KEYWORD_RULES
