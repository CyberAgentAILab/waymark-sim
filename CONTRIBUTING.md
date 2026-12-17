# Contributing

Thanks for your interest in waymark-sim. This page covers setting up a development
environment, running the checks, and getting a change merged. It is the same text on
GitHub and on the documentation site, so every link in it is an absolute URL.

## Set up the environment

Everything installs into project-local [pixi](https://pixi.sh) (0.85.0 or newer) environments; there is
no `pip install` step.

```bash
git clone https://github.com/CyberAgentAILab/waymark-sim.git
cd waymark-sim
pixi install              # default env: sim core + render + viser
pixi install -e docs      # only if you edit the documentation site
```

The optional `ros`, `omnivla` and `full` environments, and the optional asset
downloads, are described in
[Setup & environments](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/getting-started.md).

## Run the checks

Before opening a pull request, run the checks:

```bash
pixi run check-hooks      # format check + lint + typecheck + test suite
```

The pieces run on their own too: `pixi run format`, `pixi run lint`,
`pixi run typecheck`, `pixi run test`. CI runs `format-check`, `lint`, `typecheck`
and `pixi run test-ci`, which leaves out `render` as well as `ros` and `omnivla`, so a green CI run says nothing
about rendering, ROS or OmniVLA; run the matching suite yourself when a change touches
those parts.

### Test markers

`pixi run test` includes every test except `ros` and `omnivla`; `render` needs
working offscreen GL and `slow` takes over 30 seconds. See
[Test markers](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/tasks.md#test-markers)
for environment requirements and the commands for each suite.

### Running individual tests

While you iterate, run only the tests you touch instead of the whole suite:

```bash
pixi run test tests/test_collision.py                         # one file
pixi run test tests/test_collision.py::test_free_space_motion  # one test
pixi run test -k lidar -m "not slow and not ros and not omnivla"  # by keyword, skipping slow tests
```

Use the pixi tasks rather than a bare `pixi run pytest`: every task runs under
`clean-env`, which keeps a system ROS sourced in your shell from leaking into the
environment. A second `-m` replaces the task's own marker filter, so repeat
`not ros and not omnivla` in it.

The full task list is in
[Tasks & quality](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/tasks.md).

## Branches, commits and pull requests

1. **Open an issue first** describing the change, unless one already exists.
2. **Branch from `main`** as `<type>/<issue-number>-<short-description>`, for example
   `feat/42-lidar-noise` or `fix/77-robot-radius-keyerror`.
3. **Commit in [Conventional Commits](https://www.conventionalcommits.org/) form**,
   `<type>: <description> (#<issue-number>)`, with types such as `feat`, `fix`, `docs`,
   `refactor`, `test`, `ci` and `chore`. Keep each commit focused on one change.
4. **Open a pull request against `main`**, title it the same way, and fill in the
   pull request template. Put a closing keyword (`Closes #42`) in it so the issue closes
   on merge.
5. A maintainer reviews and merges the pull request once the checks pass.

## Documentation

The documentation site is built with [Zensical](https://zensical.org/) from the
Markdown under
[`docs/`](https://github.com/CyberAgentAILab/waymark-sim/tree/main/docs); its
navigation lives in
[`zensical.toml`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/zensical.toml).
When a change adds or alters a feature or a specification, update the matching page
in the same pull request.

```bash
pixi run -e docs docs-serve   # live preview at http://127.0.0.1:8000
pixi run -e docs docs-build   # strict build into site/; fails on a broken page link or anchor
```

The strict build checks the links between pages under `docs/`, but not the links
in this guide: the docs site includes it as a snippet, and its links are absolute
GitHub URLs. Check those by hand when you change them.

Adding a world recipe has its own guide:
[Adding a recipe](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/adding-a-recipe.md).

## License

waymark-sim is licensed under the
[Apache License 2.0](https://github.com/CyberAgentAILab/waymark-sim/blob/main/LICENSE).
A contribution you submit is licensed under the same terms (Section 5 of the license),
so there is no CLA to sign and no `Signed-off-by` (DCO) line to add.

Every Python file under `src/`, `scripts/` and `tests/` starts with an SPDX line —
on the line after the shebang when there is one:

```python
# SPDX-License-Identifier: Apache-2.0
```

Record the source of ported code in
[`NOTICE`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/NOTICE).
When a separate upstream license applies, include it in the file's SPDX
expression, for example `Apache-2.0 AND MIT`, and add that expression to
`PORTED_FILE_LICENSES` in `tests/test_spdx_headers.py`. An approved port under
the project's Apache-2.0 license uses the default SPDX expression checked by
that test.
