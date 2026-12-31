from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from scripts.verify_release import verify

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


def test_only_expected_action_triggers_exist() -> None:
    assert {path.name for path in WORKFLOWS.glob("*.yml")} == {"ci.yml", "release.yml"}
    ci = load("ci.yml")
    release = load("release.yml")

    assert ci["on"] == {"pull_request": {"branches": ["main"]}}
    assert release["on"] == {"release": {"types": ["created"]}}


@pytest.mark.parametrize("name", ["ci.yml", "release.yml"])
def test_all_actions_are_pinned_to_full_commit_shas(name: str) -> None:
    references = action_references(load(name))
    assert references
    assert all(PINNED_ACTION.fullmatch(reference) for reference in references)


def test_pr_ci_cannot_execute_fork_or_non_owner_code() -> None:
    workflow = load("ci.yml")
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["concurrency"]["cancel-in-progress"] == "true"
    job = workflow["jobs"]["validate"]
    condition = job["if"]
    assert "github.repository == 'aniongithub/operator-mcp'" in condition
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition
    assert "github.event.pull_request.user.login == github.repository_owner" in condition
    assert "github.actor == github.repository_owner" in condition
    assert "devcontainers/ci@" in " ".join(action_references(workflow))
    run_command = job["steps"][1]["with"]["runCmd"]
    for command in ("python -m pytest -q", "ruff check .", "mypy", "python -m build"):
        assert command in run_command


def test_release_is_owner_created_from_main_and_oidc_only() -> None:
    workflow = load("release.yml")
    assert workflow["permissions"] == {}
    assert workflow["concurrency"]["cancel-in-progress"] == "false"
    validate = workflow["jobs"]["validate"]
    publish = workflow["jobs"]["publish"]
    assert validate["permissions"] == {"contents": "read"}
    assert publish["permissions"] == {"contents": "write", "id-token": "write"}
    assert publish["environment"] == "pypi"
    assert publish["needs"] == "validate"
    for job in (validate, publish):
        condition = job["if"]
        for required in (
            "github.repository == 'aniongithub/operator-mcp'",
            "github.actor == github.repository_owner",
            "github.event.release.author.login == github.repository_owner",
            "github.event.release.target_commitish == 'main'",
        ):
            assert required in condition
    assert "github.event.release.draft == false" in validate["if"]
    assert "github.event.release.prerelease == false" in validate["if"]
    text = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "git merge-base --is-ancestor HEAD refs/remotes/origin/main" in text
    assert "python scripts/verify_release.py \"${RELEASE_TAG}\"" in text
    assert "gh release upload \"${RELEASE_TAG}\" dist/* --clobber" in text
    assert "actions/download-artifact@" in text
    assert "pypa/gh-action-pypi-publish@" in text
    assert "password:" not in text
    assert "workflow_dispatch" not in text
    assert "push:" not in text


def test_release_version_must_match_canonical_package_metadata(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nversion = "1.2.3"\n', encoding="utf-8")

    assert verify("v1.2.3", pyproject) == "1.2.3"
    with pytest.raises(ValueError, match="does not match"):
        verify("v1.2.4", pyproject)
    with pytest.raises(ValueError, match="canonical"):
        verify("v01.2.3", pyproject)
    with pytest.raises(ValueError, match="v<PEP440-version>"):
        verify("1.2.3", pyproject)
