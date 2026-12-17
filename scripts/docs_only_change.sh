#!/usr/bin/env bash
# Exit 0 when every file changed between <base-ref> and HEAD is under docs/ or
# is zensical.toml or zensical.ja.toml, 1 otherwise. CI runs only the `docs`-marked
# tests on a docs-only pull request; any failure here falls back to the full suite.
set -euo pipefail

base_ref="${1:?usage: docs_only_change.sh <base-ref>}"
# --no-renames: a detected rename lists only its new path, so code moved into docs/
# would otherwise read as a docs-only change and skip the suite.
changed_files=$(git diff --name-only --no-renames "$base_ref"...HEAD)

if [ -z "$changed_files" ]; then
    echo "no changes against $base_ref: running the full suite"
    exit 1
fi
if grep -qvE '^(docs/|zensical(\.ja)?\.toml$)' <<<"$changed_files"; then
    echo "changes outside docs/ against $base_ref: running the full suite"
    exit 1
fi
echo "docs-only change against $base_ref: running only the docs-marked tests"
