# Setup & environments

For your first run, follow the [Quick start](quick-start.md). This page covers
environment choices, optional downloads and platform details.

Everything installs into project-local [pixi](https://pixi.sh) (0.85.0 or newer) environments,
including ROS 2 Jazzy via RoboStack. `pyproject.toml` declares no runtime deps —
all Python packages come from pixi. Python is pinned to `3.12`.

## The five environments

```bash
pixi install              # default: sim core + render + viser
pixi install -e ros       # ROS 2 Jazzy + Nav2 + RViz (optional)
pixi install -e omnivla   # + PyTorch 2.6 / OmniVLA        (optional, needs a GPU)
pixi install -e vlm       # + openai client / VLM navigation (optional, needs an endpoint)
pixi install -e full      # everything in one env: viser + render + torch + ROS 2
```

A sixth, `docs`, holds only [Zensical](https://zensical.org/) for building this site
(`pixi run docs-serve` / `docs-build`); it carries no default feature, so it never pulls the
sim's own stack.

!!! warning
    Never `source /opt/ros/…` in the same shell as the ros/full
    env. Python sim, test and docs tasks use `clean-env` to prevent a system ROS
    leaking `PYTHONPATH`/`AMENT_PREFIX_PATH`/`LD_LIBRARY_PATH`. `rviz` instead
    preserves display variables and resets ROS paths explicitly;
    `docs-only-change` uses host Bash and Git.

## OmniVLA setup {#omnivla}

[OmniVLA](https://github.com/NHirose/OmniVLA) is a 7B OpenVLA-OFT model used
unmodified from a git submodule (never pip-installed — see
[Policies](policies.md)). From a fresh clone:

```bash
git submodule update --init            # third_party/OmniVLA (code)
pixi install -e omnivla                # torch 2.6.0 + moojink transformers fork
pixi run -e omnivla omnivla-download   # -> checkpoints/omnivla-original (~16 GB, resumable)
pixi run -e omnivla omnivla-smoke      # one forward pass — verifies the install
```

| requirement | detail |
|---|---|
| GPU | CUDA 12, ≥&nbsp;20&nbsp;GB VRAM (bf16, ~15&nbsp;GiB peak). Shares the GPU with the EGL renderer. |
| submodule | `third_party/OmniVLA` — **required**; the loader raises `FileNotFoundError` asking for `git submodule update --init` if it is missing. |
| checkpoint | `NHirose/omnivla-original` → `checkpoints/omnivla-original` (git-ignored). Resolution order: explicit arg &gt; `WAYMARK_OMNIVLA_CHECKPOINT` &gt; the default path. |

The default download is pinned to commit
[`e36a84d4923c041149d441f93f3bdb7092bb5f07`](https://huggingface.co/NHirose/omnivla-original/tree/e36a84d4923c041149d441f93f3bdb7092bb5f07)
of `NHirose/omnivla-original`. The command prints the selected repo and revision
before downloading. Override it with `--revision` (a Hugging Face branch, tag, or
commit); use a full commit SHA for reproducible experiments because branches and
tags can move. A different `--repo` requires an explicit `--revision`.

For a reproducible download, choose an **empty output directory**. Existing
checkpoint directories are never deleted automatically: resuming into one may
leave old files that are absent from the selected revision. For example, with a
new output directory:

```bash
pixi run -e omnivla omnivla-download --revision e36a84d4923c041149d441f93f3bdb7092bb5f07 --out checkpoints/omnivla-e36a84d
```

Select that directory with the existing `--checkpoint` option or
`WAYMARK_OMNIVLA_CHECKPOINT` when running inference. For another model repository,
pass both `--repo OWNER/MODEL` and `--revision FULL_COMMIT_SHA`, plus a separate
empty `--out` directory; substitute the actual repository and commit. Downloading
another repository does not imply compatibility with the OmniVLA loader.

### Why the inference dependencies are pinned

The `omnivla` and `full` environments install only the inference dependencies;
the submodule is not pip-installed with its training stack. The upstream baseline
is [OmniVLA's dependency declaration at the submodule commit][omnivla-deps].
Its transformers URL does not specify a revision; this project fixes the
[OpenVLA-OFT fork to commit `bc339d9`][transformers-deps] for reproducibility.

| adopted value | reason to retain it | checks before updating |
|---|---|---|
| `torch==2.6.0`, `torchvision==0.21.0` | This matched pair resolves in both `omnivla` and the ROS `full` environment. PyTorch 2.6 fixes [CVE-2025-32434](https://github.com/pytorch/pytorch/security/advisories/GHSA-53q9-r3pm-6pq6). | Resolve both environments and check NumPy interoperability, checkpoint loading and GPU inference in each. |
| transformers fork at `bc339d9ad707454c0c115970db43c260067c61ab` | Upstream explicitly requires this fork for bidirectional attention over action tokens and parallel decoding. Retain the selected commit until a replacement is checked against that behavior. | Check processor/model loading, action decoding and closed-loop behavior; a stock transformers release needs the same checks. |
| `tokenizers==0.19.1` | Matches OmniVLA's exact pin. The adopted fork permits `>=0.19,<0.20`; it does **not** require `0.19.1` specifically. Relaxing the project's exact pin is unverified. | Check prompt tokenization, action token IDs and checkpoint processor loading, then GPU inference. |
| `timm==0.9.10` | Matches OmniVLA's exact pin for the vision stack. No narrower compatibility reason has been established; relaxing it is unverified. | Check vision backbone loading and image preprocessing, then GPU inference. |

For each inference update, run `pixi run -e omnivla omnivla-smoke`,
`pixi run -e omnivla test-omnivla` and `pixi run -e omnivla omnivla-eval`
with the same checkpoint and evaluation settings before and after; repeat with
`-e full` to check the combined ROS environment. Compare decoded actions and
success/SPL as well as whether the commands finish.

Use the checkpoint from the pinned revision above. The loader requests
`weights_only=True` for the projector and action head state dictionaries.
The checkpoint includes weights derived from Llama 2.
If you redistribute those weights, include the Llama 2 agreement and the attribution
in a Notice file required by section 1(b).
Check the [Llama 2 Community License](https://ai.meta.com/llama/license/) and its
Acceptable Use Policy before downloading, using or redistributing the weights.

[omnivla-deps]: https://github.com/NHirose/OmniVLA/blob/5182600cb4a9ee07684e17cdd2a6cbafc56b8a68/pyproject.toml
[transformers-deps]: https://github.com/moojink/transformers-openvla-oft/blob/bc339d9ad707454c0c115970db43c260067c61ab/setup.py

## Photo textures (optional)

CC0 PBR map sets from [ambientCG](https://ambientcg.com) (~116&nbsp;MB, 28
variants across 14 slots) replace the procedural surfaces on floors, walls, pillars, paths,
storefront and building cladding, kiosks, info boards, promo bins, fountains and the
ceiling. Floors are 2K because they fill more of the frame than anything else and are seen
from 0.4&nbsp;m; everything else is 1K, and `fast` downsamples to 512&nbsp;px.

```bash
pixi run fetch-textures   # -> src/waymark_sim/assets/textures/ (git-ignored JPGs)
pixi run fetch-all        # meshes + textures in one go
```

One zip per variant carries colour, normal, occlusion, roughness and displacement, so a full
map set costs a single download. Raw bytes are written verbatim, so the pinned
`sha256` in `assets/textures/manifest.yaml` is reproducible anywhere. A mismatch
fails the task and leaves the existing file intact. For an independently verified
source change, rerun with `--force --update-hashes`. Without the download,
every surface falls back to its procedural generator, so a fresh clone and the test suite
never need the network.

## Mesh assets (optional)

CC0 photoscanned meshes from Poly Haven replace procedural plants, planters,
trees, statues, benches, street lamps and floor clutter. Supermarket fixtures
use [parametric geometry](rendering.md#photorealism).

The default download transfers about 59 MB of source files. The optional
`tree` category adds about 1.29 GB, including a 949 MB pine mesh and a 208 MB
jacaranda mesh. Simplifying the pine alone has taken over 20 minutes and about
8 GB of process memory. Use a host with more than 8 GB of available memory for
the tree scans.

New entries are authored with `pixi run polyhaven-entry --slug <slug> --category
<category>`, which prints a ready-to-paste manifest block from the Poly Haven
API — the sibling `.bin` and texture URLs it emits are exactly the lines that get
mistyped by hand, and a wrong one fails silently into a procedural prism. Open the model
before pasting: if the download stages several copies of the object, pass
`--single-instance`.

```bash
pixi run fetch-assets   # -> src/waymark_sim/assets/meshes/ (git-ignored GLBs)
pixi run fetch-assets -- --only tree   # optional large scans
```

The fetcher checks the downloaded source SHA-256 before normalization. A mismatch
fails the task and leaves the existing GLB intact. Use `--force --update-hashes`
only after verifying the upstream change.

Without them everything still works — entities fall back to parametric fixtures or
procedural textures. The catalog lives in
`src/waymark_sim/assets/meshes/manifest.yaml` (only the manifest is tracked, the
GLBs are fetched). Collision, LiDAR and nav **always** use the 2D footprints; assets only
change visuals.

A GLB that cannot be read emits a warning with its path and uses the procedural
mesh for that draw. A later draw can pick up a repaired file. If fetching fails
to reduce an oversized mesh to the triangle budget, the command reports a failed
asset and preserves any existing GLB.

### How a mesh meets its footprint {#asset-fit}

The footprint is the truth — it is what the collision checker and the planner treat as
solid — so `scale_mode` decides how the mesh is made to agree with it, never the
other way round.

- `stretch` — non-uniform, fills the footprint and the height exactly. Only for
  what is genuinely a flat panel.
- `uniform` — isotropic fit to the footprint's **xy**, and deliberately free
  to stand **taller than `entity.height`**. That height is the catalog's
  semantic prism height, not a ceiling: a bench's 0.45&nbsp;m is its *seat*, and
  clamping the scale to it rendered the 1.6&nbsp;m mall bench at 0.59&nbsp;m — 37% of its own
  collision rectangle. A square footprint can still only be touched on one axis, which is
  geometry rather than a defect, so the test asserts contact on the binding axis and not a
  fill fraction.
- `repeat` — the same xy fit, then tiled undistorted along the long axis (a
  footprint that is a row of units rather than one object). Because the fit already caps a
  unit at the long axis, *one unit never overflows* is an inequality rather than a hope;
  before that, a 2.06&nbsp;m seating module slipped through the tile count into a
  1.6&nbsp;m bench footprint.
- `height` — the only mode anchored to `entity.height`, and the only
  one that may overhang the footprint. Lamps, trees and statues do; it is visual-only and
  collision keeps the footprint. A tree's canopy clears the robot, but a statue's skirt does
  not, so a clamp on geometry below robot height is the outstanding item here.

## Rendering & system quirks {#quirks}

| concern | what &amp; why |
|---|---|
| EGL / glvnd | `PYOPENGL_PLATFORM=egl` is set before pyrender (and before CUDA) imports; conda `libopengl` makes EGL and GL resolve through the same glvnd dispatch. Software fallback: OSMesa (`PYOPENGL_PLATFORM=osmesa`) — but the pixi environment bundles it (`mesalib`) on macOS (osx-arm64) only, so on Linux it needs the system's libOSMesa. That switch only takes effect when you set `PYOPENGL_PLATFORM=osmesa` after entering `pixi shell` and then run Python directly — not when exported before `pixi shell` and not through `pixi run` tasks: on Linux the pixi activation sets `PYOPENGL_PLATFORM=egl` again and the `clean-env` tasks drop the shell's environment. `probe_gl()` does a 16×16 offscreen render to verify. When `EGL_DEVICE_ID` is unset, it runs that probe on each EGL device in turn and keeps the first that renders, because pyrender opens device `EGL_DEVICE_ID`, defaulting to 0 — on WSL2 that is a `/dev/dri` node the user may not open without membership in the `render` / `video` groups, while the D3D12 device after it works. Setting `EGL_DEVICE_ID` yourself picks the device and skips the search; the host-side fix is `sudo usermod -aG render,video $USER` followed by `wsl --shutdown`. |
| PyOpenGL pin | pyrender hard-pins `PyOpenGL==3.1.0` (broken on Python 3.12); overridden to `3.1.6`. |
| numpy 1 ↔ 2 | `pixi.toml` leaves NumPy unpinned (`"*"`), including the default render env; ROS/full use RoboStack's NumPy 2 stack. The core must use APIs valid under both, and `render/_gl.py` restores `np.infty` for pyrender. There is no current `numpy<2` constraint. |
| ROS isolation | ROS tasks pin `ROS_DOMAIN_ID=42` to isolate DDS traffic. Match it only if you want external ROS nodes to reach the bridge. |
| macOS (osx-arm64) | the default env installs natively on Apple Silicon; the `ros` and `omnivla` features (and their environments) stay linux-64-only. Rendering goes through Mesa's software OSMesa (`mesalib<25` — Mesa 25 dropped OSMesa), which conda-forge resolves to **softpipe**, the unoptimized reference rasterizer rather than llvmpipe — see *macOS native GL* below for what that costs and how to opt out. `render/_gl.py` neutralizes pyrender's hard-coded 2x Retina viewport scale, which would otherwise shrink and offset headless renders on darwin. |
| macOS native GL | `pixi run gl -- <script> …` sets `WAYMARK_GL=pyglet`, which makes `render/_gl.py` *unset* `PYOPENGL_PLATFORM` — pyrender picks `PygletPlatform` on that variable's **absence**, and it takes a separate variable because the activation above exports the name itself. That reaches Apple's own GL (`4.1 Metal`): a 320×240 `front_rgb` on the supermarket drops 8238&nbsp;ms → 23&nbsp;ms and `--quality high` 69&nbsp;s → 173&nbsp;ms, all four camera keys matching OSMesa to within antialiasing noise. Opt-in only: pyglet needs a WindowServer connection, so SSH, `launchd`, CI **or merely a sleeping display** leaves CoreGraphics' active-display list empty and raises `IndexError` — `caffeinate -d` for unattended runs. |

### Rendering dependency update checks

These pins apply wherever the `render` feature is enabled, except `mesalib`,
which is installed only on `osx-arm64`:

| adopted value | reason to retain it | checks before updating |
|---|---|---|
| `pyrender==0.1.45` | The renderer relies on this version's internals: the GL bootstrap (`src/waymark_sim/render/_gl.py`) patches NumPy's removed `np.infty`, macOS viewport scaling and shadow-map constants. Retain this baseline until those adaptations and the [shader fork](rendering.md) are checked; no evidence establishes that the exact version is otherwise mandatory. | Run `pixi run test-render` on Linux EGL and macOS OSMesa/native GL; check shader differences, viewport size, shadows and NumPy 2 support before removing shims. |
| PyOpenGL override `==3.1.6` | [pyrender 0.1.45's declaration][pyrender-deps] requires `==3.1.0`. The comments in `pixi.toml` report Python 3.12 `glGenTextures` ctypes handler failures with that version, motivating the override. It does not establish that `3.1.6` is the only working version; relaxing it is unverified. | Check Python 3.12 texture creation and `pixi run test-render` on each supported GL platform. |
| `mesalib<25` | The comments in `pixi.toml` record that Mesa 25 dropped OSMesa; this upper bound preserves macOS's headless software backend. It is a project platform constraint, not a pyrender dependency pin. | Before raising the bound, verify the selected package supplies `libOSMesa` and renders headlessly with no display, then run `pixi run test-render` on macOS. |

[pyrender-deps]: https://github.com/mmatl/pyrender/blob/efb663894de2ff4eec8310338a083da845099ae6/setup.py
