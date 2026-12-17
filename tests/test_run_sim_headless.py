# SPDX-License-Identifier: Apache-2.0
"""`scripts/run_sim.py --headless --record` against the plain A* loop it composes."""

import sys
from pathlib import Path

import numpy as np
import pytest

from waymark_sim import runners
from waymark_sim.oracle.astar_oracle import AStarOracle

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_sim

STEPS = 40


def plain_astar_loop(recipe: str, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The same seed driven with no script around it: the reference for the recording."""
    env = runners.make_env(recipe, camera=False, policy="astar")
    obs, info = env.reset(seed=seed)
    oracle = AStarOracle(env)
    oracle.reset(obs, info)
    poses, actions = [], []
    for _ in range(STEPS):
        action = oracle(obs, info)
        obs, _, _, _, info = env.step(action)
        poses.append(env.true_pose)
        actions.append(np.asarray(action, dtype=np.float32))
    env.close()
    return np.asarray(poses), np.asarray(actions)


@pytest.mark.parametrize(("recipe", "seed"), [("restaurant", 0), ("supermarket", 3)])
def test_a_headless_recording_matches_the_plain_astar_loop(monkeypatch, tmp_path, recipe, seed):
    record = tmp_path / "trajectory.npz"
    argv = ["run_sim.py", "--headless", "--no-camera", "--speed", "1000"]
    argv += ["--recipe", recipe, "--seed", str(seed), "--max-steps", str(STEPS)]
    monkeypatch.setattr(sys, "argv", [*argv, "--record", str(record)])
    run_sim.main()
    poses, actions = plain_astar_loop(recipe, seed)
    with np.load(record) as recorded:
        np.testing.assert_array_equal(recorded["poses"], poses)
        np.testing.assert_array_equal(recorded["actions"], actions)


def test_ctrl_c_still_saves_the_recording(monkeypatch, tmp_path):
    def interrupted(_seconds: float) -> None:
        raise KeyboardInterrupt

    record = tmp_path / "trajectory.npz"
    monkeypatch.setattr(run_sim.time, "sleep", interrupted)
    argv = ["run_sim.py", "--headless", "--no-camera", "--max-steps", "5", "--record", str(record)]
    monkeypatch.setattr(sys, "argv", argv)
    run_sim.main()
    with np.load(record) as recorded:
        assert len(recorded["poses"]) == 1


def test_a_dict_action_records_its_pose_but_no_action(tmp_path):
    record = tmp_path / "trajectory.npz"
    trajectory: list = []
    run_sim.record_step(trajectory, np.zeros(3), {"waypoint": [1.0, 0.0]})
    run_sim.record_step(trajectory, np.ones(3), np.array([0.5, 0.1]))
    run_sim.save_trajectory(str(record), trajectory)
    with np.load(record) as recorded:
        np.testing.assert_array_equal(recorded["poses"], [np.zeros(3), np.ones(3)])
        np.testing.assert_array_equal(recorded["actions"], np.array([[0.5, 0.1]], dtype=np.float32))
