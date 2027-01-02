from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
PINNED_ACTION = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")


def load(name: str) -> dict:
    return yaml.load((WORKFLOWS / name).read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def action_references(workflow: dict) -> list[str]:
    return [
        step["uses"].split(" #", 1)[0]
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "uses" in step
    ]


def test_only_owner_pr_ci_action_trigger_exists() -> None:
    assert {path.name for path in WORKFLOWS.glob("*.yml")} == {"ci.yml"}
    assert load("ci.yml")["on"] == {"pull_request": {"branches": ["main"]}}


def test_all_actions_are_pinned_to_full_commit_shas() -> None:
    references = action_references(load("ci.yml"))
    assert references
    assert all(PINNED_ACTION.fullmatch(reference) for reference in references)


def test_generated_compose_override_is_bootstrapped_before_devcontainer_action() -> None:
    config = json.loads((ROOT / ".devcontainer" / "devcontainer.json").read_text(encoding="utf-8"))
    assert "docker-compose.worktree.yml" in config["dockerComposeFile"]
    assert config["initializeCommand"] == "bash .devcontainer/init.sh"

    steps = load("ci.yml")["jobs"]["validate"]["steps"]
    devcontainer_index = next(
        index
        for index, step in enumerate(steps)
        if step.get("uses", "").startswith("devcontainers/ci@")
    )
    assert steps[devcontainer_index - 1]["run"] == config["initializeCommand"]


def test_pr_ci_cannot_execute_fork_or_non_owner_code() -> None:
    workflow = load("ci.yml")
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"]["cancel-in-progress"] == "true"
    job = workflow["jobs"]["validate"]
    assert job["env"] == {"BUILDX_BAKE_ENTITLEMENTS_FS": "0"}
    condition = job["if"]
    assert "github.repository == 'aniongithub/operator-mcp'" in condition
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert "github.event.pull_request.user.login == github.repository_owner" in condition
    assert "github.actor == github.repository_owner" in condition
    assert "devcontainers/ci@" in " ".join(action_references(workflow))
    devcontainer_step = next(
        step for step in job["steps"] if step.get("uses", "").startswith("devcontainers/ci@")
    )
    run_command = devcontainer_step["with"]["runCmd"]
    for command in (
        "python -m pytest -q",
        "ruff check .",
        "mypy",
        "python -m build",
        "python -m pip check",
    ):
        assert command in run_command


def test_no_release_or_pypi_publishing_path_exists() -> None:
    workflow_text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "release:" not in workflow_text
    assert "id-token" not in workflow_text
    assert "pypa/gh-action-pypi-publish" not in workflow_text
    assert "publish" not in workflow_text.lower()
