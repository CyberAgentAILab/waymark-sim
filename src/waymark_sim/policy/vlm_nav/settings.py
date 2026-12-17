# SPDX-License-Identifier: Apache-2.0
"""Which VLM runs, and where its endpoint, key and model name come from.

One git-ignored env file per backend, ``configs/env/<backend>.env``, with the
same three keys in both. The file is the only channel: an exported variable could
send one backend's key to another backend's endpoint, so none is read. This is the
only place that reads the files.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[4]
ENV_DIR = REPO_ROOT / "configs" / "env"
BASE_URL_KEY = "VLM_BASE_URL"
API_KEY_KEY = "VLM_API_KEY"
MODEL_KEY = "VLM_MODEL"
# The base URL is optional: the OpenAI SDK's default endpoint is the one wanted.
REQUIRED_KEYS = (API_KEY_KEY, MODEL_KEY)
COMMENT_PREFIX = "#"
KEY_VALUE_SEPARATOR = "="


class VLMBackend(StrEnum):
    """Which env file is read, and which client talks to the endpoint."""

    QWEN = "qwen"
    OPENAI = "openai"


class Thinking(StrEnum):
    """Whether the model reasons at length before it answers."""

    OFF = "off"
    ON = "on"


class MapCondition(StrEnum):
    """What map material the VLM is shown."""

    NONE = "none"
    RAW_YAML = "raw-yaml"
    SUMMARY_IMAGE = "summary-image"


class VLMNavOptions(NamedTuple):
    """Which VLM drives, and what it is shown."""

    backend: VLMBackend = VLMBackend.QWEN
    # Mapless runs do far worse, so showing the map is what an unconfigured run should do.
    map_condition: MapCondition = MapCondition.SUMMARY_IMAGE
    thinking: Thinking = Thinking.OFF
    record: Path | None = None
    replay: Path | None = None


class VLMSettings(NamedTuple):
    """One backend's endpoint; ``base_url`` None means the SDK's default."""

    base_url: str | None
    api_key: str
    model: str


class VLMConfigError(RuntimeError):
    """The env file leaves a required key unset."""


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=value lines of an env file; comments and blank lines skipped."""
    if not path.is_file():
        return {}
    pairs = (
        line.strip().partition(KEY_VALUE_SEPARATOR)
        for line in path.read_text().splitlines()
        if line.strip()
        and not line.strip().startswith(COMMENT_PREFIX)
        and KEY_VALUE_SEPARATOR in line
    )
    return {key.strip(): value.strip() for key, _, value in pairs}


def load_vlm_settings(backend: VLMBackend, env_dir: Path = ENV_DIR) -> VLMSettings:
    """The backend's settings, from its env file alone."""
    path = env_dir / f"{backend}.env"
    values = read_env_file(path)
    missing = [key for key in REQUIRED_KEYS if not values.get(key)]
    if missing:
        raise VLMConfigError(
            f"{', '.join(missing)} not set: write them to {path} (copy {path.name}.example)"
        )
    return VLMSettings(values.get(BASE_URL_KEY) or None, values[API_KEY_KEY], values[MODEL_KEY])
