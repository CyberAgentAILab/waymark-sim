# SPDX-License-Identifier: Apache-2.0
"""Every Python source carries an SPDX license line.

The line sits on the first line, or on the second after a shebang, so a new file
that forgets it fails here instead of reaching the public mirror unlabelled.

The files are found by walking the source directories rather than by asking git:
pixi tasks run under `clean-env`, which keeps `git` off PATH. The walk covers every
tracked file and also flags a new one before it is committed.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("src", "scripts", "tests")
SPDX_TAG = "SPDX-License-Identifier:"
HEADER_LINES = 2
PROJECT_LICENSE = "Apache-2.0"
# Ports with a separate upstream license use these overrides. The VLM port uses
# the default Apache-2.0 expression documented in NOTICE.
PORTED_FILE_LICENSES = {
    "src/waymark_sim/policy/omnivla_adapters.py": "Apache-2.0 AND MIT",
    "src/waymark_sim/policy/omnivla_policy.py": "Apache-2.0 AND MIT",
}


def _python_sources() -> list[Path]:
    return [
        path
        for directory in SOURCE_DIRS
        for path in sorted((REPO_ROOT / directory).rglob("*.py"))
        if "__pycache__" not in path.parts
    ]


def _spdx_expression(path: Path) -> str | None:
    with path.open(encoding="utf-8") as source:
        head = [source.readline() for _ in range(HEADER_LINES)]
    tagged = [line for line in head if SPDX_TAG in line]
    if not tagged:
        return None
    return tagged[0].split(SPDX_TAG, 1)[1].strip()


def test_every_python_source_has_an_spdx_line():
    files = _python_sources()
    assert files, f"no Python sources found under {SOURCE_DIRS}"
    missing = [str(path.relative_to(REPO_ROOT)) for path in files if _spdx_expression(path) is None]
    assert not missing, f"no '{SPDX_TAG}' in the first {HEADER_LINES} lines: {missing}"


def test_spdx_expression_matches_the_expected_license():
    expected = {
        str(path.relative_to(REPO_ROOT)): PORTED_FILE_LICENSES.get(
            str(path.relative_to(REPO_ROOT)), PROJECT_LICENSE
        )
        for path in _python_sources()
    }
    actual = {name: _spdx_expression(REPO_ROOT / name) for name in expected}
    wrong = {name: actual[name] for name in expected if actual[name] != expected[name]}
    assert not wrong, f"SPDX expression differs from the expected license: {wrong}"
