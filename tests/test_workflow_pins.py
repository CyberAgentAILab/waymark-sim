# SPDX-License-Identifier: Apache-2.0
"""Workflow pixi versions agree with the workspace's required version.

Action dependency pins are checked by `gh actions-lock --verify` in CI.
"""

import tomllib
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"


def _workflow_files() -> list[Path]:
    return sorted([*WORKFLOW_DIR.glob("*.yml"), *WORKFLOW_DIR.glob("*.yaml")])


def test_workflows_exist() -> None:
    assert _workflow_files(), f"no workflows found under {WORKFLOW_DIR}"


def test_ci_runs_the_pixi_version_the_workspace_requires() -> None:
    """`requires-pixi` and every setup-pixi `pixi-version` name the same release.

    Dependabot bumps action versions, not the pixi binary they install, so the two are
    moved by hand; a mismatch would run CI on a pixi the docs no longer promise, or
    stop every job on the `requires-pixi` check.
    """
    manifest = tomllib.loads((REPO_ROOT / "pixi.toml").read_text(encoding="utf-8"))
    required = manifest["workspace"]["requires-pixi"]
    assert required.startswith(">="), required
    expected = f"v{required.removeprefix('>=')}"
    installed = [
        f"{workflow.name}: {step.get('with', {}).get('pixi-version')}"
        for workflow in _workflow_files()
        for job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].values()
        for step in job.get("steps", [])
        if step.get("uses", "").startswith("prefix-dev/setup-pixi@")
    ]
    assert installed, "no setup-pixi step found"
    assert all(entry.endswith(f": {expected}") for entry in installed), (
        f"set pixi-version to {expected} (requires-pixi {required}): {installed}"
    )
