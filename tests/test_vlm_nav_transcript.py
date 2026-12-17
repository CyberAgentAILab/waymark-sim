# SPDX-License-Identifier: Apache-2.0
"""Local transcript file handling for the record and replay clients."""

import json
from types import SimpleNamespace

import pytest

from waymark_sim.policy.vlm_nav.clients import TokenUsage, VLMError, VLMReply
from waymark_sim.policy.vlm_nav.settings import VLMConfigError
from waymark_sim.policy.vlm_nav.transcript import RecordingVLM, ReplayVLM

ASK = ([], {}, "pose", 2)


def test_replay_consumes_failed_and_successful_calls_in_sequence(tmp_path):
    reply = VLMReply({"x": 0.123456789}, "unused", TokenUsage(10, 2, 8, None), 1.5, 2)
    responses = iter([VLMError("provider unavailable"), reply])

    def ask(*_args):
        outcome = next(responses)
        if isinstance(outcome, VLMError):
            raise outcome
        return outcome

    path = tmp_path / "replies.jsonl"
    recorder = RecordingVLM(SimpleNamespace(ask=ask, model="live"), path)
    with pytest.raises(VLMError, match="provider unavailable"):
        recorder.ask(*ASK)
    assert recorder.ask(*ASK) is reply

    replay = ReplayVLM(path)
    with pytest.raises(VLMError, match="provider unavailable"):
        replay.ask(*ASK)
    assert replay.ask(*ASK) == reply._replace(reasoning=None, latency_seconds=0.0)
    with pytest.raises(VLMError, match="exhausted"):
        replay.ask(*ASK)


def test_recording_does_not_overwrite_an_existing_transcript(tmp_path):
    path = tmp_path / "replies.jsonl"
    path.write_text("previous run")
    with pytest.raises(VLMConfigError, match="cannot create VLM transcript"):
        RecordingVLM(SimpleNamespace(), path)
    assert path.read_text() == "previous run"


@pytest.mark.parametrize("entry", ["{", "[]", json.dumps({"answer": {}, "sends": 3})])
def test_invalid_entries_and_over_budget_sends_report_the_line(tmp_path, entry):
    path = tmp_path / "replies.jsonl"
    path.write_text(entry)
    with pytest.raises(VLMError, match="invalid VLM transcript entry on line 1"):
        ReplayVLM(path).ask(*ASK)
