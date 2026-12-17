# SPDX-License-Identifier: Apache-2.0
"""Edit a YAML world document in the browser.

    pixi run world-document -- --recipe restaurant   # -> out/world_document/world_document.yaml
    pixi run world-editor -- out/world_document/world_document.yaml

Open http://localhost:8080. Every edit is checked against the ``generate_world`` gate, and
``save`` writes back to ``document`` only when the gate accepts it. The server listens on
localhost; ``--host 0.0.0.0`` lets anyone who reaches the port edit and overwrite the file.
See ``waymark_sim.viz.world_editor``.
"""

from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

import yaml

from waymark_sim.viz.world_editor import DEFAULT_HOST, WorldEditor


def main() -> None:
    arguments = _parse_arguments()
    try:
        WorldEditor(
            arguments.document, host=arguments.host, port=arguments.port, seed=arguments.seed
        )
    except (OSError, KeyError, ValueError, yaml.YAMLError) as error:
        # A missing or malformed document is a user error: one line, no traceback.
        sys.exit(f"error: {error}")
    print(f"world editor: http://localhost:{arguments.port}  (Ctrl+C to quit)")
    threading.Event().wait()


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("document", type=Path, help="YAML world document to edit")
    parser.add_argument("--host", default=DEFAULT_HOST, help="address the viser server binds")
    parser.add_argument("--port", type=int, default=8080, help="viser port")
    parser.add_argument("--seed", type=int, default=0, help="mesh / instruction seed for checks")
    return parser.parse_args()


if __name__ == "__main__":
    main()
