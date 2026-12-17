# SPDX-License-Identifier: Apache-2.0
"""Download OmniVLA checkpoints from Hugging Face (resumable, ~16 GB).

Usage: pixi run -e omnivla omnivla-download [--revision COMMIT] [--out DIR]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

DEFAULT_REPO = "NHirose/omnivla-original"
DEFAULT_REVISION = "e36a84d4923c041149d441f93f3bdb7092bb5f07"
DEFAULT_DIR = Path("checkpoints")
PIXI_ARGUMENT_SEPARATOR = "--"


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument(
        "--revision", help="Hugging Face branch/tag/commit; use a commit SHA for reproducibility"
    )
    parser.add_argument("--out", type=Path, help="target dir (default: checkpoints/<repo name>)")
    # Pixi forwards its separator; this CLI has no positional arguments.
    arguments = parser.parse_args(
        [argument for argument in argv if argument != PIXI_ARGUMENT_SEPARATOR]
    )
    if arguments.revision == "":
        parser.error("--revision must not be empty")
    if arguments.revision is None and arguments.repo != DEFAULT_REPO:
        parser.error("--revision is required when --repo differs from " + DEFAULT_REPO)
    return arguments


def main() -> None:
    arguments = parse_arguments(sys.argv[1:])
    revision = arguments.revision or DEFAULT_REVISION
    output_directory = arguments.out or DEFAULT_DIR / arguments.repo.split("/")[-1]
    print(f"downloading checkpoint: {arguments.repo}@{revision} -> {output_directory}")
    output_directory.mkdir(parents=True, exist_ok=True)
    checkpoint_path = snapshot_download(
        repo_id=arguments.repo, revision=revision, local_dir=output_directory
    )
    print(f"checkpoint ready: {checkpoint_path}")


if __name__ == "__main__":
    main()
