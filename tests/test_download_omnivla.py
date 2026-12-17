# SPDX-License-Identifier: Apache-2.0
"""Offline CLI contracts of the checkpoint downloader; no checkpoint or Hub install needed."""

import runpy
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "download_omnivla.py"
APPROVED_REVISION = "e36a84d4923c041149d441f93f3bdb7092bb5f07"


@pytest.fixture
def download_cli(monkeypatch, tmp_path):
    download = Mock(return_value="downloaded-checkpoint")
    hub = ModuleType("huggingface_hub")
    monkeypatch.setattr(hub, "snapshot_download", download, raising=False)
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    monkeypatch.chdir(tmp_path)
    return download


@pytest.mark.parametrize(
    "case",
    [
        ([], "NHirose/omnivla-original", APPROVED_REVISION, "checkpoints/omnivla-original"),
        (
            ["--repo", "NHirose/omnivla-original"],
            "NHirose/omnivla-original",
            APPROVED_REVISION,
            "checkpoints/omnivla-original",
        ),
        (
            ["--revision", "release-tag"],
            "NHirose/omnivla-original",
            "release-tag",
            "checkpoints/omnivla-original",
        ),
        (
            ["--repo", "team/model", "--revision", "branch-name"],
            "team/model",
            "branch-name",
            "checkpoints/model",
        ),
        (
            ["--", "--revision", "another-commit", "--out", "custom/checkpoint"],
            "NHirose/omnivla-original",
            "another-commit",
            "custom/checkpoint",
        ),
    ],
)
def test_download_selection(case, download_cli, monkeypatch, capsys):
    arguments, repository, revision, output_path = case
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *arguments])
    runpy.run_path(str(SCRIPT), run_name="__main__")
    download_cli.assert_called_once_with(
        repo_id=repository, revision=revision, local_dir=Path(output_path)
    )
    assert Path(output_path).is_dir()
    output = capsys.readouterr().out
    assert f"{repository}@{revision}" in output
    assert "checkpoint ready: downloaded-checkpoint" in output


@pytest.mark.parametrize(
    "arguments, message",
    [
        (["--repo", "team/model"], "--revision is required"),
        (["--repo", "team/model", "--revision", ""], "--revision must not be empty"),
        (["--revision", ""], "--revision must not be empty"),
    ],
)
def test_invalid_revision_stops_before_download(
    arguments, message, download_cli, monkeypatch, capsys
):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), *arguments])
    with pytest.raises(SystemExit) as error:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert error.value.code == 2
    assert message in capsys.readouterr().err
    download_cli.assert_not_called()
    assert not Path("checkpoints").exists()


def test_existing_checkpoint_files_are_preserved(download_cli, monkeypatch, tmp_path):
    checkpoint = tmp_path / "existing-checkpoint"
    checkpoint.mkdir()
    old_file = checkpoint / "old-file.txt"
    old_file.write_text("preserve local files")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--out", str(checkpoint)])
    runpy.run_path(str(SCRIPT), run_name="__main__")
    assert old_file.read_text() == "preserve local files"
    download_cli.assert_called_once()
