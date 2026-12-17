# SPDX-License-Identifier: Apache-2.0
"""Record and replay VLM calls as one JSON object per line."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from waymark_sim.policy.vlm_nav.clients import (
    ContentPart,
    JsonObject,
    PoseVLM,
    TokenUsage,
    VLMError,
    VLMReply,
)
from waymark_sim.policy.vlm_nav.settings import VLMConfigError


class RecordingVLM:
    """Pass each call through and append its outcome before returning to the policy."""

    def __init__(self, backend: PoseVLM, path: Path):
        self.backend = backend
        self.path = path
        try:
            with path.open("x", encoding="utf-8"):
                pass
        except OSError as error:
            raise VLMConfigError(
                f"cannot create VLM transcript {str(path)!r}: {error.strerror}"
            ) from error

    @property
    def model(self) -> str:
        return self.backend.model

    def ask(
        self, parts: list[ContentPart], schema: JsonObject, schema_name: str, max_sends: int
    ) -> VLMReply:
        try:
            reply = self.backend.ask(parts, schema, schema_name, max_sends)
        except VLMError as error:
            self._write({"error": str(error)})
            raise
        self._write({"answer": reply.answer, "usage": reply.usage._asdict(), "sends": reply.sends})
        return reply

    def _write(self, outcome: dict[str, Any]) -> None:
        try:
            line = json.dumps(outcome, allow_nan=False) + "\n"
            with self.path.open("a", encoding="utf-8") as transcript:
                transcript.write(line)
        except (OSError, ValueError) as error:
            raise VLMError(f"cannot write VLM transcript {str(self.path)!r}") from error


class ReplayVLM:
    """Consume recorded calls in order, independently of prompts and the live backend."""

    model = "replay"

    def __init__(self, path: Path):
        try:
            self._lines = enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        except (OSError, UnicodeError) as error:
            raise VLMConfigError(f"cannot read VLM transcript {str(path)!r}") from error

    def ask(
        self, parts: list[ContentPart], schema: JsonObject, schema_name: str, max_sends: int
    ) -> VLMReply:
        try:
            line_number, line = next(self._lines)
        except StopIteration:
            raise VLMError("VLM replay transcript is exhausted") from None
        try:
            return read_outcome(line, max_sends)
        except (KeyError, TypeError, ValueError) as error:
            raise VLMError(f"invalid VLM transcript entry on line {line_number}") from error


def read_outcome(line: str, max_sends: int) -> VLMReply:
    outcome = json.loads(line)
    if not isinstance(outcome, dict):
        raise ValueError("transcript entry must be an object")
    if isinstance(error := outcome.get("error"), str):
        raise VLMError(error if error.isprintable() else repr(error))
    answer, sends = outcome["answer"], outcome["sends"]
    if not isinstance(answer, dict) or type(sends) is not int or not 1 <= sends <= max_sends:
        raise ValueError("invalid answer or send count")
    usage = TokenUsage(**outcome["usage"])
    counts: tuple[int, ...] = (usage.input, usage.cached, usage.output)
    if usage.reasoning is not None:
        counts = (*counts, usage.reasoning)
    if any(type(count) is not int or count < 0 for count in counts):
        raise ValueError("invalid token usage")
    return VLMReply(answer, None, usage, 0.0, sends)
