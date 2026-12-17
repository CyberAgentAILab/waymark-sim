# SPDX-License-Identifier: Apache-2.0
"""GL platform bootstrap. Import pyrender ONLY through this module.

PYOPENGL_PLATFORM must be set before OpenGL/pyrender is imported (and before
anything initializes CUDA when embedding large models later: initialize the
renderer before importing torch). The platform cannot be switched after
import, so it is frozen at the first OpenGL import. pixi's activation sets the
per-platform default; the alternatives are opt-in through the environment:

    PYOPENGL_PLATFORM=osmesa python ...     # software rendering fallback; pixi
                                            # bundles OSMesa on osx-arm64 only, so
                                            # Linux needs the system's libOSMesa
                                            # (set it after entering `pixi shell` and
                                            # run python directly: the activation
                                            # and `pixi run` tasks re-pin egl)
    pixi run gl -- <script> ...             # macOS' own GL; see _gl_platform
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping


def _gl_platform(env: Mapping[str, str]) -> str:
    """Which platform pyrender should select, from the environment.

    "pyglet" is requested by *unsetting* PYOPENGL_PLATFORM, since offscreen.py
    keys on that variable's absence and understands no value naming it. Asking
    takes a second variable, because pixi's per-platform activation exports
    PYOPENGL_PLATFORM itself and so overrides anything inherited for that name.
    """
    requested = env.get("WAYMARK_GL", "").strip().lower()
    if requested == "pyglet":
        return requested
    if requested:
        raise ValueError(f"WAYMARK_GL must be unset or 'pyglet', got {requested!r}")
    return env.get("PYOPENGL_PLATFORM", "egl")


# Read this rather than os.environ: on the pyglet path the variable is absent.
GL_PLATFORM = _gl_platform(os.environ)
if GL_PLATFORM == "pyglet":
    os.environ.pop("PYOPENGL_PLATFORM", None)
else:
    os.environ["PYOPENGL_PLATFORM"] = GL_PLATFORM

import numpy as np  # noqa: E402

# pyrender 0.1.45 still references np.infty, which numpy 2 removed. Restore
# the alias before pyrender is imported (this module is the only import site).
if not hasattr(np, "infty"):
    np.infty = np.inf  # noqa: NPY201 -- restoring the alias is the point

import pyrender  # noqa: E402

# pyrender doubles the viewport on macOS (its Renderer.dpscale) to support
# Retina windows; headless OSMesa/EGL has no such scaling, so it only shrinks
# and offsets the image. Undo it for the headless platforms this module sets --
# but not for pyglet, whose hidden window really is Retina, so rendering at 2x
# and resampling down is what pyrender intends.
if sys.platform == "darwin" and GL_PLATFORM in ("osmesa", "egl"):
    _renderer_init = pyrender.renderer.Renderer.__init__

    def _headless_renderer_init(self, viewport_width, viewport_height, point_size=1.0):
        _renderer_init(self, viewport_width, viewport_height, point_size)
        self.dpscale = 1
        self.viewport_width = viewport_width  # re-apply through the setters at 1x
        self.viewport_height = viewport_height

    pyrender.renderer.Renderer.__init__ = _headless_renderer_init

# pyrender's stock 2048 px shadow map is too coarse for our world scale: over a
# plaza the shadow camera spans ~106 m, giving 10 cm texels, and the resulting
# depth error shows up as acne blotches tens of metres from the caster. 4096
# removes almost all of it (8192 removes all of it, at 256 MB of VRAM per light).
#
# It has to be patched at BOTH import sites: `light.py` sizes the depth texture
# from its own `from .constants import SHADOW_TEX_SZ`, and `renderer.py` sets the
# shadow pass viewport from a separate one. Changing only one silently disables
# shadows, because the viewport and the texture then disagree.
#
# Deliberately a single process-wide value rather than a per-quality knob: the
# textures are cached on each light while the viewport is read per pass, so two
# renderers wanting different sizes in one process would break each other.
SHADOW_MAP_PX = 4096

pyrender.light.SHADOW_TEX_SZ = SHADOW_MAP_PX
pyrender.renderer.SHADOW_TEX_SZ = SHADOW_MAP_PX

_PLATFORM: str | None = None


def _first_working_device(device_count: int, try_device: Callable[[int], None]) -> int:
    """Index of the first device `try_device` accepts; raises with every failure."""
    failures = []
    for index in range(device_count):
        try:
            try_device(index)
            return index
        except Exception as error:
            failures.append(f"device {index}: {error!r}")
    raise RuntimeError("; ".join(failures) or "EGL reports no devices")


def _render_probe() -> None:
    scene = pyrender.Scene()
    scene.add(pyrender.PerspectiveCamera(yfov=1.0), pose=np.eye(4))
    renderer = pyrender.OffscreenRenderer(16, 16)
    renderer.render(scene)
    renderer.delete()


def _probe_egl_devices() -> None:
    """Run the probe on each EGL device until one renders, and keep that one.

    pyrender opens device EGL_DEVICE_ID, defaulting to 0, and device 0 can be a
    /dev/dri node the user may not open -- e.g. on WSL2 without membership in
    the render/video groups -- while a later device (the D3D12 one) works. The
    chosen index is left in EGL_DEVICE_ID for every later OffscreenRenderer.
    """
    from pyrender.platforms import egl

    try:
        device_count = len(egl.query_devices())
    except RuntimeError:  # no EGL_EXT_device_enumeration: pyrender uses the default display
        _render_probe()
        return

    def try_device(index: int) -> None:
        os.environ["EGL_DEVICE_ID"] = str(index)
        _render_probe()

    try:
        _first_working_device(device_count, try_device)
    except RuntimeError:
        os.environ.pop("EGL_DEVICE_ID", None)
        raise


def probe_gl() -> str:
    """Verify offscreen rendering works; returns the platform name.

    On EGL without an explicit EGL_DEVICE_ID, this also picks the device.
    """
    global _PLATFORM
    if _PLATFORM is not None:
        return _PLATFORM
    platform = GL_PLATFORM
    try:
        if platform == "egl" and "EGL_DEVICE_ID" not in os.environ:
            _probe_egl_devices()
        else:
            _render_probe()
        _PLATFORM = platform
        return _PLATFORM
    except Exception as error:
        hint = {
            "egl": (
                " (EGL_DEVICE_ID picks a device; on WSL2 a refused /dev/dri node needs"
                " `sudo usermod -aG render,video $USER` and `wsl --shutdown`. For"
                " software rendering try PYOPENGL_PLATFORM=osmesa; pixi bundles"
                " OSMesa on osx-arm64 only, so on Linux it needs the system's libOSMesa;"
                " this works only when set after entering `pixi shell` and running python"
                " directly, because the activation and `pixi run` tasks re-pin"
                " PYOPENGL_PLATFORM=egl on Linux)"
            ),
            "pyglet": " (needs a GUI session with an awake display; unset WAYMARK_GL for osmesa)",
        }.get(platform, "")
        raise RuntimeError(f"offscreen GL init failed on {platform!r}: {error}{hint}") from error
