# SPDX-License-Identifier: Apache-2.0
"""Regenerate the world document JSON Schema published with the documentation."""

import json
from pathlib import Path

from waymark_sim.gen.world_document import document_json_schema

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "docs/schema/world_document.schema.json"


def main() -> None:
    schema = document_json_schema()
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(SCHEMA_PATH)


if __name__ == "__main__":
    main()
