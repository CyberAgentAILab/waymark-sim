# SPDX-License-Identifier: Apache-2.0
"""Command-line options shared by the simulator and clip capture."""

import argparse
from pathlib import Path

from waymark_sim.policy.vlm_nav.settings import MapCondition, Thinking, VLMBackend, VLMNavOptions


def add_vlm_arguments(parser: argparse.ArgumentParser) -> None:
    defaults = VLMNavOptions()
    parser.add_argument(
        "--vlm-backend", type=VLMBackend, choices=list(VLMBackend), default=defaults.backend
    )
    parser.add_argument(
        "--vlm-map", type=MapCondition, choices=list(MapCondition), default=defaults.map_condition
    )
    parser.add_argument(
        "--vlm-thinking", type=Thinking, choices=list(Thinking), default=defaults.thinking
    )
    transcript = parser.add_mutually_exclusive_group()
    transcript.add_argument("--vlm-record", type=Path, help="write VLM replies to a new JSONL file")
    transcript.add_argument("--vlm-replay", type=Path, help="replay VLM replies from a JSONL file")


def vlm_options(parser: argparse.ArgumentParser, args: argparse.Namespace) -> VLMNavOptions:
    if args.policy != "vlm" and (args.vlm_record is not None or args.vlm_replay is not None):
        parser.error("--vlm-record and --vlm-replay require --policy vlm")
    return VLMNavOptions(
        args.vlm_backend, args.vlm_map, args.vlm_thinking, args.vlm_record, args.vlm_replay
    )
