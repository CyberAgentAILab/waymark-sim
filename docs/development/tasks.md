# Tasks & quality

## pixi tasks

| task | what it does |
|---|---|
| `pixi run check-hooks` | format check + lint + typecheck + full test suite |
| `pixi run test` / `format` / `lint` / `typecheck` | individual dev tasks (ruff + mypy + pytest) |
| `pixi run actions-lock` / `actions-lock-check` | regenerate the GitHub Actions lockfile / verify it against workflows and upstream repositories (requires the host's authenticated `gh` and `actions-lock` extension) |
| `pixi run test-ci` / `test-render` | the suite CI runs (no `ros` / `omnivla` / `render`) / only the `render` tests |
| `pixi run test-ci-docs` / `docs-only-change -- <base-ref>` | the tests a docs-only pull request runs in CI (`docs` marker) / exit 0 when every change against `<base-ref>` is under `docs/` or is `zensical.toml` or `zensical.ja.toml` |
| `pixi run gen-maps` | floor-map tiles for all recipes/seeds → `out/floormaps/` |
| `pixi run gen-world` | one world → every artifact under `out/<world_id>/` |
| `pixi run world-document` | export a recipe (default restaurant, seed 0), check its grid/entity round trip and write a preview under `out/world_document/`; `--document FILE` checks an edited layout, `--document FILE --json` emits one structured result. See [Usage](../world-document.md#usage) for stages, errors and preview behavior. |
| `pixi run world-document-schema` | regenerate `docs/schema/world_document.schema.json` from the loader keys, entity flags and catalog (see [JSON Schema for editors](../world-document.md#json-schema-for-editors)) |
| `pixi run world-editor -- <doc.yaml>` | edit a world document in the browser (`--host`, default `127.0.0.1`; `--port`, `--seed`); every edit is checked against the `generate_world` gate and `save` refuses a rejected document (see [Editing a world document](../env-api.md#world-editor)) |
| `pixi run catalog` | every catalog category with its `names`, `height`, `landmark`, `texture` and `color_choices` keys, plus the footprint `size: [w, d]` values the shipped recipes use at seeds 0–2 (top 5 by frequency, with the recipes); `--json` prints the same as an array for an agent writing a world document (see [Entity records](../world-document.md#entity-records)) |
| `pixi run oracle-eval` | closed-loop A* oracle eval (success rate / SPL) |
| `pixi run render-preview` | camera preview grid (pinhole/wide/fisheye × 4 views) |
| `pixi run recipe-examples` | matched floor map, initial front view and generated instruction for one recipe ([examples](../recipes.md)) |
| `pixi run gl -- <args>` | run <code>python &lt;script&#124;-m module&gt; …</code> on macOS' native GL instead of software OSMesa — orders of magnitude faster, needs a GUI session (see [Rendering &amp; system quirks](../getting-started.md#quirks)) |
| `pixi run fetch-assets` | download + normalize CC0 mesh assets (`--only CAT`, `--force`) |
| `pixi run fetch-textures` / `fetch-all` | download CC0 photo PBR map sets / both asset kinds (`--only SLOT`, `--update-hashes`) |
| `pixi run polyhaven-entry` | print a manifest block for a Poly Haven model (`--slug`, `--category`, `--res`, `--scale-mode`, `--single-instance`) |
| `pixi run capture-astar` / `-e omnivla capture-omnivla` / `-e full capture-nav2` / `-e vlm capture-vlm` | render the per-policy demo clips → `docs/img/demo_*.{gif,mp4}` by default; use `--out` and `--stem` for experiments ([recording guide](../recording.md)) |
| `pixi run sim` | sim + policy + viser (`--policy …`, `--headless` for batch) |
| `pixi run -e omnivla sim-omnivla` | sim driven by OmniVLA + viser |
| `pixi run -e vlm sim-vlm` | sim driven by a VLM behind an API + viser (`--vlm-backend`, `--vlm-map`, `--vlm-thinking`; needs `configs/env/<backend>.env`) |
| `pixi run -e omnivla omnivla-download` / `omnivla-smoke` / `omnivla-eval` | fetch checkpoint (~16 GB) / one forward pass / closed-loop eval |
| `pixi run -e full sim-nav2` | sim + Nav2 closed loop (drives via `/cmd_vel`) + viser |
| `pixi run -e ros bridge` / `nav2` / `rviz` | standalone sim↔ROS bridge / minimal Nav2 stack / RViz |
| `pixi run -e ros nav2-eval` | batch Nav2 closed-loop eval (fresh stack per seed) |
| `pixi run -e ros test-ros` / `-e omnivla test-omnivla` | ROS / OmniVLA integration tests |
| `pixi run docs-serve` | live preview of this documentation site at `http://127.0.0.1:8000` (Zensical, `docs` env) |
| `pixi run docs-build` | build the site into `site/` with `zensical build --clean --strict` — fails on a broken page link or anchor |

While `docs-serve` is waiting for requests, press Ctrl+C to stop it. It releases the
port, prints a short shutdown message and exits with status `130` without a Python
traceback. When launching the Python script directly, `subprocess` reports `130`
rather than signal return code `-2`; pixi can report its own SIGINT termination.

## Test markers

Pytest markers gate the environment-specific suites: `ros` (needs the ros env),
`render` (offscreen GL: on linux-64 an EGL driver from the host, since the pixi
environment bundles the OSMesa software fallback on osx-arm64 only), `slow` (&gt;30&nbsp;s), `omnivla`
(omnivla env + GPU + checkpoint). The default `pixi run test` runs everything
*except* `ros` and `omnivla`.

The `docs` marker selects documentation checks, including the world document
examples, translation freshness and the preview server. The `assets` marker
selects checks that exercise downloaded GLBs.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and every push to `main`, on a
GitHub-hosted `ubuntu-latest` runner with the locked pixi `default` environment:

```bash
pixi run format-check
pixi run lint
pixi run typecheck
pixi run test-ci        # or, on a docs-only pull request: pixi run test-ci-docs
```

On a pull request, the test step first runs `pixi run docs-only-change origin/<base>`
(the checkout fetches full history for this). When every changed file is under `docs/`
or is `zensical.toml` or `zensical.ja.toml`, it runs `pixi run test-ci-docs`.
Other PRs, pushes to `main`, manual `workflow_dispatch` runs and failed
docs-only checks run `pixi run fetch-assets --only bench` followed by `pixi run test-ci`.
The full CI suite includes `slow` tests such as the published oracle baseline and
multi-seed generation checks. The bench download exercises the GLB footprint checks
with both shipped bench variants. Format check, lint and typecheck run every time.

Three markers are left out, because the hosted runner cannot provide what they need:

| marker | why CI skips it | run it locally with |
|---|---|---|
| `ros` | needs the RoboStack ROS 2 `ros` environment and a DDS network | `pixi run -e ros test-ros` |
| `omnivla` | needs the `omnivla` environment, a CUDA GPU and the ~16&nbsp;GB checkpoint | `pixi run -e omnivla test-omnivla` |
| `render` | on `linux-64` the `default` environment renders through EGL only — activation pins `PYOPENGL_PLATFORM=egl`, and the OSMesa software fallback (`mesalib`) is installed on `osx-arm64` alone — so it needs an EGL driver from the host, which the CI job does not set up | `pixi run test` (or `pixi run test-render`) |

A green CI run therefore says nothing about rendering, ROS or OmniVLA. Run the
matching suite yourself before merging a change that touches those parts.

Actions in `.github/workflows/` use full version tags, with exact commits and
source repository identities recorded in `.github/workflows/actions.lock`.
The lockfile also covers actions called by composite actions. CI's `lockfile`
job runs the official `gh actions-lock --verify` check, including upstream
provenance checks, independently of the pixi test environment. Checkouts run
with `persist-credentials: false`. Dependabot (`.github/dependabot.yml`) opens
one weekly pull request that updates action versions and their lockfile entries
together, proposing a release only once it is seven days old (`cooldown`;
security updates are not delayed).

To add or change an action, install GitHub CLI, authenticate with `gh auth login`,
then run these commands from the repository root:

```bash
gh extension install github/gh-actions-lock --pin v0.4.1
pixi run actions-lock
pixi run actions-lock-check
```

Review and commit the workflow changes and generated lockfile together; never
edit `actions.lock` by hand. Re-run the generator after adding a workflow too:
Dependabot maintains existing entries but does not onboard new workflows.
Both tasks use the host's `gh` and authentication, so they do not use `clean-env`.
For an offline coverage check, use `gh actions-lock --verify-local`; it does not
verify upstream provenance. Reusable workflow calls (`jobs.<job>.uses`) still
need a full commit SHA: their dependencies belong to the called repository's
lockfile. Container images still need `@sha256:` digests. See GitHub's
[lockfile guide](https://docs.github.com/en/actions/how-tos/secure-your-work/lock-workflow-dependencies).

Both workflows cancel an older run only on a pull request, so a Pages deploy is never cut off
halfway. CI groups pushes by commit rather than by branch, so back-to-back merges
to `main` each get their own full run instead of replacing one another's pending
run. Only runs on `main` (push or manual) write the shared pixi cache
(`cache-write`); pull-request runs only read it.

## Dependency cooldown

`pixi.toml` sets `exclude-newer = "7d"`: when pixi solves, it skips every conda and
PyPI release published in the last seven days, so a compromised or broken release
has time to be caught upstream before it reaches `pixi.lock`. This is the pixi
counterpart of the Dependabot `cooldown` above. It needs pixi 0.85.0 or newer
(`requires-pixi` in `pixi.toml`; CI pins the same `pixi-version`, so move both
together; `tests/test_workflow_pins.py` fails when they differ). An older pixi stops and names the `pixi self-update --version` command
to run.

The cutoff is relative, so it moves with the clock and never needs bumping. A
locked package only gets older, so a lock that satisfied the cutoff once keeps
satisfying it: `pixi install --locked` and CI are unaffected. The cutoff applies
only when pixi solves again (`pixi add`, `pixi update`, `pixi lock`). The git
`transformers` dependency and the path dependency `waymark-sim` are not filtered.

To take a release sooner, such as a security fix, exempt it and then update that
package, because an exemption alone leaves the locked version in place:

```bash
pixi workspace exclude-newer exempt openssl==3.2.1   # this conda release, as published now
pixi workspace exclude-newer exempt --pypi viser      # a PyPI package (every release)
pixi update openssl viser                             # pull the exempted releases into pixi.lock
pixi workspace exclude-newer get                      # show the cutoff and exemptions
pixi workspace exclude-newer prune                    # drop exemptions the cutoff has caught up with
pixi workspace exclude-newer unexempt --pypi viser    # remove an exemption by hand
```

A conda exemption with a version records the current time as its own cutoff, so
it admits only builds already published, and `prune` removes it once seven days
have passed. PyPI exemptions cover every release of the package and are not
pruned, so remove them with `unexempt` once the release is a week old. Conda
exemptions rewrite the `exclude-newer` line as an inline table; PyPI ones add a
`pypi-exclude-newer` line after `platforms`. Write the reason for an exemption
in a comment above the line it lands on.

Do not set a fixed cutoff older than the newest package in `pixi.lock`: pixi
then re-solves every environment from scratch rather than only replacing the
newest packages, and versions can move in either direction.

## Quality gates

The suite enforces the invariants the design depends on:

- same-seed world identity; `World → YAML → World` round-trip equality
- artifact determinism (`world.json` / `floor_map.png` / occupancy grid / `nav_graph.json` identical for a seed)
- LiDAR matches an analytic solution; the robot never penetrates walls; collision rollback behaves
- world↔pixel round-trip error below one map cell
- connectivity across all recipes × many seeds; nav-graph reachability agrees with occupancy-grid A* (hard requirement for recipe/A* graphs; a regression test for the skeleton fallback, saving mismatching seeds); every admitted goal is at least `MIN_START_GOAL_PATH_LENGTH` of actual A* path from spawn, not just straight-line distance
- the restaurant always ships both restrooms as reachable goals — they are placed
  unconditionally rather than drawn from the room vocabulary, which used to leave some
  seeds with one of them and some with neither; its named tables cover all three seat
  sizes, and table footprints grow monotonically from the door inward. The 2/4/6 seat rule
  is pinned on the builder itself, so it holds for footprints no recipe has asked for yet
- dressing rests on the deck the fixture actually drew, not on the entity's declared
  height — a coupling the XY containment check cannot see
- every shipped `nav_graph_hint` is a pure function of the config — byte-identical on every seed — and every one of its nodes stands in free space on the robot-inflated grid (floor clutter
  is kept off them too, so the hint never claims a route the grid does not have); the restaurant's is additionally asserted to be a lattice rather than a tree
- a shipped hint is a pure function of the config — identical on every seed, which is what makes that hard requirement tractable — and the hospital's corridor band holds no seed-placed obstacle, the property behind it; its ring corridors close a loop around each island wing, so the network is not a tree
- sign boards appear only in the *visual* geometry purpose (collision / LiDAR / semantic meshes and the occupancy grid are provably unaffected); sign bitmaps are in-process deterministic
- render-time architecture likewise: `_arch/` and `_dress/` keys never collide with entity ids, never appear outside the *visual* purpose, and building the scene at any quality leaves `world.yaml` and the occupancy grid byte-identical
- facades: no glazing pane crosses a sign board, nothing standing proud of the face covers one, nothing reaches more than `MAX_PROJECTION` past the collision polygon, and a facade never costs more than 2 primitives (the alarm on the whole draw-call design)
- fixtures stay strictly inside their own footprint and height, never appear for a non-visual purpose, and are empty at `fast`; dressing never leaves its host's footprint, which is the entire argument for it not needing to be an entity
- the robot never reaches past its own collision circle or above `ROBOT_HEIGHT`, costs ≤ 6 primitives, never enters `world_meshes` under any purpose, and the ego camera provably sits inside its shell — which is why `camera_obs` hides it for `front_rgb` / `goal_rgb` and shows it for the exterior views
- its shell separates from the floor by ≥ 0.30 luminance on every recipe × seed (the assertion is on the contrast achieved, not on where any threshold sits), the choice is identical at `fast` and `high`, and it falls back to the pale shell with no floor texture downloaded
- floor clutter is **purely additive**: for five recipes × four seeds, adding it moves no existing entity, no spawn and no goal — the property the dedicated `named_rng` substream exists to buy
- no downloaded asset exceeds the triangle budget, and no mesh in any recipe — entity, ground, architecture or sign — carries a `metallicRoughnessTexture`
- every downloaded GLB, fitted at the footprints its recipes actually place it in, stays
  inside that footprint and touches at least one of its sides (`uniform` /
  `repeat` / `stretch`; `height` is exempt by design and
  pinned only on z); a tiled `repeat` unit never overflows the long axis; and every
  footprint-fitting variant has **nothing left to crop** — its largest cluster plus the
  supports under it already covers every component — the constant-free guard that stops a
  future showcase GLB being fitted as if it were one object
- every slot still falls back cleanly with nothing downloaded, so a fresh clone and the test suite never need the network
- the lighting rig stays inside pyrender's light budget, never asks a point light to cast a shadow, and never aims a directional light upward; a shadowed patch is measurably darker than its sunlit twin
- every catalog category has a `SurfaceFinish`; identity tinting covers the categories named by colour in instructions plus
  the `store` / `building` genre palettes; no material anywhere carries a `metallicRoughnessTexture`; PBR maps survive the GLB round trip, and nothing the viewer uploads on any recipe — ground included — still carries an occlusion map, while its normal and base-colour maps survive
- the forked shaders are byte-identical to pyrender's except for the ACES hunk in `mesh.frag`, and tone mapping measurably reduces highlight clipping
- Gymnasium `env_checker`; ruff format + lint; and the pure A* oracle ≥ 95% success on 5 recipes × 20 seeds

!!! note
    Run everything at once with `pixi run check-hooks`.

## Profiling

The interactive loop reports itself: `pixi run sim -- --timing` prints
per-phase timings (policy · step · viz · pip · sleep) and the effective step rate every
25 steps. The loop is paced by deadline — `sleep(max(0, t_next - now))` — so
at `--speed 1.0` a healthy run shows 5.00&nbsp;Hz with the slack in
`sleep`; a saturated phase shows up as `sleep ≈ 0` and a lower Hz.

For flame graphs, `py-spy` ships in the dev feature. pixi tasks run under
`clean-env`, so attach to the running PID rather than wrapping the command:

```bash
pixi run sim &                                        # or any other entry point
pixi run py-spy record --pid $(pgrep -f run_sim.py) -o flame.svg
# kernels with ptrace_scope=1 need: sudo -E .pixi/envs/default/bin/py-spy ...
```

## Documentation translations

Both languages share the header template in `overrides/partials/source.html`.
It preserves the repository link and icon while disabling automatic GitHub
release, star and fork lookups, so browsing the docs does not depend on the
GitHub API rate limit. The preview also rebuilds when a template changes.

The language switcher keeps the current page when changing languages. The build
rewrites visible language anchors to the matching page and head alternate links
to the language roots: Zensical uses those roots to fetch each `sitemap.xml`.
Visible language anchors use `target="_self"` so the theme follows their explicit
page URLs even when a sitemap is empty. Both URL types are relative so previews
and GitHub Pages subpaths work. When
checking theme changes, inspect sitemap requests from a nested page such as
`development/tasks/` as well as the language switcher destinations.

English pages under `docs/` are the canonical documentation. Japanese pages use
matching paths under `docs/ja/`: for example, `docs/development/tasks.md` maps to
`docs/ja/development/tasks.md`. Translate prose while preserving all code,
commands, identifiers and configuration keys verbatim. Keep English fragment IDs
as explicit anchors on translated headings so links remain valid. Both languages
share the images in `docs/img/`; do not duplicate image files under `docs/ja/`.

Keep the navigation in `zensical.toml` and `zensical.ja.toml` mirrored when adding,
removing or moving pages. The Japanese configuration uses the corresponding
Japanese paths and labels.

```bash
pixi run -e docs docs-build --strict
pixi run -e docs docs-serve
pixi run -e docs docs-check-translations
pixi run -e docs docs-check-translations --strict
```

The build command builds both the English site in `site/` and the Japanese site
in `site/ja/`; `--strict` rejects broken page links and anchors. The preview serves
both languages and rebuilds them when files change, using a full page reload.
The translation checker warns about missing translations or outdated source
metadata. CI runs it in warning mode; the optional `--strict` command exits
nonzero on findings and can gate local checks.

Each Japanese page begins with source metadata:

```markdown
<!-- translation-source: FULL_BASE_ENGLISH_COMMIT_SHA -->
<!-- translation-source-sha256: SHA256_OF_CURRENT_ENGLISH_BYTES -->
```

Record the full commit SHA of the base English page, and a SHA-256 digest of the
current English file bytes. Obtain them with:

```bash
git log -1 --format=%H -- docs/PAGE.md
sha256sum docs/PAGE.md
```

The translated contributing page also expands the root `CONTRIBUTING.md` snippet.
Its metadata must track that included source as well:

```markdown
<!-- translation-include: CONTRIBUTING.md FULL_BASE_INCLUDE_COMMIT_SHA -->
<!-- translation-include-sha256: CONTRIBUTING.md SHA256_OF_CURRENT_INCLUDE_BYTES -->
```

Use `git log -1 --format=%H -- CONTRIBUTING.md` and `sha256sum CONTRIBUTING.md`
for those values. Changes to either the English page or an included source require
reviewing and updating the Japanese translation. Refresh the metadata only after
that review; copying new hashes alone hides an outdated translation.
