#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Warn when Japanese translations no longer match their recorded English sources."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_REVISION = re.compile(r"<!-- translation-source: [0-9a-f]{40} -->")
SOURCE_DIGEST = re.compile(r"<!-- translation-source-sha256: ([0-9a-f]{64}) -->")
INCLUDE_DIGEST = re.compile(r"<!-- translation-include-sha256: ([\w./-]+) ([0-9a-f]{64}) -->")


def translation_warnings(source: Path, translated: Path, root: Path) -> list[str]:
    if not translated.is_file():
        return [f"Missing translation: {translated.relative_to(root)}"]
    text = translated.read_text(encoding="utf-8").split("\n#", 1)[0]
    warnings = []
    if not SOURCE_REVISION.search(text):
        warnings.append(f"Missing source commit: {translated.relative_to(root)}")
    digest = SOURCE_DIGEST.search(text)
    if digest is None or digest[1] != hashlib.sha256(source.read_bytes()).hexdigest():
        warnings.append(
            f"Stale translation: {translated.relative_to(root)} "
            f"(source: {source.relative_to(root)})"
        )
    warnings.extend(_include_warnings(text, translated.relative_to(root), root))
    return warnings


def _include_warnings(text: str, translated: Path, root: Path) -> list[str]:
    warnings = []
    for include, recorded_digest in INCLUDE_DIGEST.findall(text):
        included = root / include
        if (
            not included.is_file()
            or recorded_digest != hashlib.sha256(included.read_bytes()).hexdigest()
        ):
            warnings.append(f"Stale translation: {translated} (include: {include})")
    return warnings


def check_translations(root: Path) -> list[str]:
    sources = sorted(
        path
        for path in (root / "docs").rglob("*.md")
        if "ja" not in path.relative_to(root / "docs").parts
    )
    warnings = []
    for source in sources:
        translated = root / "docs/ja" / source.relative_to(root / "docs")
        warnings.extend(translation_warnings(source, translated, root))
    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict", action="store_true", help="Fail on stale or missing translations"
    )
    arguments = parser.parse_args()
    warnings = check_translations(ROOT)
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    if warnings and arguments.strict:
        return 1
    print(f"Translation check: {len(warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
