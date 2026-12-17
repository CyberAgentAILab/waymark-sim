# SPDX-License-Identifier: Apache-2.0
import networkx as nx
import numpy as np
import pytest
from gymnasium.utils.env_checker import check_env

from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv
from waymark_sim.gen.common import box_entity
from waymark_sim.gen.generate import generate_world
from waymark_sim.maps.occupancy import OCCUPIED


@pytest.fixture(scope="module")
def env():
    e = WaymarkEnv(recipe="supermarket")
    yield e
    e.close()


def test_gymnasium_env_checker(env):
    check_env(env, skip_render_check=True)


def test_obs_schema(env):
    obs, _info = env.reset(seed=3)
    assert set(obs) == {"lidar", "pose", "goal_local"}
    assert obs["lidar"].dtype == np.float32 and obs["lidar"].shape == (360,)
    assert obs["pose"].dtype == np.float32 and obs["pose"].shape == (3,)
    assert obs["goal_local"].dtype == np.float32 and obs["goal_local"].shape == (3,)
    assert obs in env.observation_space


def test_reset_info_completeness(env):
    _, info = env.reset(seed=3)
    for key in (
        "world_id",
        "episode_id",
        "instruction",
        "collision",
        "collision_count",
        "true_pose",
        "success",
        "distance_to_goal",
        "shortest_path_length",
        "floor_map_meta",
        "nav_graph",
        "nav_graph_json",
        "instruction_texts",
    ):
        assert key in info, key
    assert isinstance(info["nav_graph"], nx.Graph)
    assert info["shortest_path_length"] > 0
    assert {"origin", "resolution", "height_px"} <= set(info["floor_map_meta"])
    assert info["instruction"].strip()


def test_step_moves_robot(env):
    obs0, _ = env.reset(seed=3)
    obs1, _reward, terminated, _truncated, info = env.step(np.array([0.5, 0.0], dtype=np.float32))
    # 0.5 m/s for one control period (0.2 s) = 0.1 m forward.
    d = np.linalg.norm(obs1["pose"][:2] - obs0["pose"][:2])
    np.testing.assert_allclose(d, 0.1, atol=1e-5)
    assert not terminated
    assert info["collision_count"] == 0


def test_episode_reproducibility(env):
    rng = np.random.default_rng(0)
    actions = [rng.uniform([-0.2, -1.0], [1.0, 1.0]).astype(np.float32) for _ in range(30)]

    def rollout():
        obs, _ = env.reset(seed=7)
        seq = [obs]
        for a in actions:
            obs, *_ = env.step(a)
            seq.append(obs)
        return seq

    s0, s1 = rollout(), rollout()
    for o0, o1 in zip(s0, s1, strict=True):
        for k in o0:
            np.testing.assert_array_equal(o0[k], o1[k])


def test_collision_flag_and_count(env):
    env.reset(seed=3)
    hit = False
    for _ in range(200):
        _, _, terminated, truncated, info = env.step(np.array([1.0, 0.0], dtype=np.float32))
        if info["collision"]:
            hit = True
            break
        if terminated or truncated:
            break
    assert hit and info["collision_count"] >= 1


def test_success_when_goal_reached(env):
    env.reset(seed=3)
    goal = env.goal
    env.apply_command({"type": "teleport", "pose": [goal.pose[0], goal.pose[1], 0.0]})
    _, reward, terminated, _, info = env.step(np.zeros(2, dtype=np.float32))
    assert terminated and info["success"] and reward == 1.0


def test_set_goal_command(env):
    obs, _ = env.reset(seed=3)
    env.apply_command({"type": "set_goal", "pose": [5.0, 5.0, 0.0]})
    obs2, *_ = env.step(np.zeros(2, dtype=np.float32))
    assert env.goal.pose[:2] == (5.0, 5.0)
    assert not np.allclose(obs["goal_local"], obs2["goal_local"])


def test_set_instruction_command(env):
    _, info = env.reset(seed=3)
    original = info["instruction"]
    assert original  # recipes always generate one

    env.apply_command({"type": "set_instruction", "text": "go to the ATM"})
    _, _, _, _, info = env.step(np.zeros(2, dtype=np.float32))
    assert info["instruction"] == "go to the ATM"

    env.apply_command({"type": "set_instruction", "text": ""})  # empty restores
    _, _, _, _, info = env.step(np.zeros(2, dtype=np.float32))
    assert info["instruction"] == original

    env.apply_command({"type": "set_instruction", "text": "temporary"})
    _, info = env.reset(seed=3)  # reset clears the override
    assert info["instruction"] == original


def test_waypoints_action_mode(env):
    obs, _ = env.reset(seed=3)
    start = obs["pose"][:2].copy()
    action = {
        "mode": "waypoints",
        "waypoints": np.array([[0.5, 0.0, 0.0], [1.0, 0.0, 0.0]], dtype=np.float32),
    }
    obs, *_ = env.step(action)
    for _ in range(20):  # keep following the stored path
        obs, *_ = env.step({"mode": "waypoints"})
    moved = np.linalg.norm(obs["pose"][:2] - start)
    assert moved > 0.5  # drove roughly a meter along the waypoints


def test_optional_obs_keys():
    env = WaymarkEnv(
        recipe="supermarket",
        obs_config=ObsConfig(
            floor_map_rgb=True, floor_map_semantic=True, instruction=True, collision=True
        ),
        sim_config=SimConfig(max_episode_steps=10),
    )
    try:
        obs, _ = env.reset(seed=1)
        assert obs["floor_map_rgb"].shape == (400, 600, 3)
        assert obs["floor_map_semantic"].shape[1:] == (400, 600)
        assert isinstance(obs["instruction"], str) and obs["instruction"]
        assert obs["collision"] in (0, 1)
        assert obs in env.observation_space
    finally:
        env.close()


@pytest.mark.parametrize("map_key", ["floor_map_rgb", "floor_map_semantic"])
def test_editing_floor_map_observations_leaves_cached_map_intact(map_key):
    env = WaymarkEnv(recipe="supermarket", obs_config=ObsConfig(**{map_key: True}))
    try:
        obs, _ = env.reset(seed=3)
        original = obs[map_key].copy()
        assert original.any()
        obs[map_key].fill(0)

        step_obs, *_ = env.step(np.zeros(2, dtype=np.float32))
        np.testing.assert_array_equal(step_obs[map_key], original)
        step_obs[map_key].fill(0)

        env.reset(seed=4)
        reset_obs, _ = env.reset(seed=3)
        np.testing.assert_array_equal(reset_obs[map_key], original)
    finally:
        env.close()


def test_camera_obs_requires_renderer():
    with pytest.raises(ValueError, match="render_config"):
        WaymarkEnv(obs_config=ObsConfig(front_rgb=True))


def test_plaza_lidar_range_override():
    env = WaymarkEnv(recipe="plaza")
    try:
        assert env.lidar_config.range_max == 30.0
        obs, _ = env.reset(seed=0)
        assert float(obs["lidar"].max()) <= 30.0
    finally:
        env.close()


def test_editing_episode_nav_graph_does_not_change_the_cached_polyline():
    env = WaymarkEnv(recipe="supermarket")
    try:
        _, info = env.reset(seed=0)
        graph = env.get_nav_graph()
        assert info["nav_graph"] is graph
        edge = next(iter(graph.edges))
        polyline = graph.edges[edge]["polyline"]
        original = polyline.copy()
        polyline[0, 0] += 1.0

        env.reset(seed=1)
        _, info = env.reset(seed=0)

        np.testing.assert_array_equal(info["nav_graph"].edges[edge]["polyline"], original)
    finally:
        env.close()


def test_edited_world_is_not_served_from_the_derived_cache():
    """An edited World keeps its world_id, so a caller-supplied world must
    bypass the env's per-world_id cache instead of reusing stale grids."""
    env = WaymarkEnv(recipe="supermarket")
    try:
        env.reset(seed=3)
        original_occupied = int((env.get_occupancy_grid().data == OCCUPIED).sum())
        edited = env.get_world()
        # Add an obstacle in open floor; the world_id stays the same.
        x, y, _ = edited.spawn
        edited.entities.append(box_entity("added_box", "trash_bin", (x, y, 0.0), 1.0, 1.0, 0.9))
        env.reset(options={"world": edited})
        assert int((env.get_occupancy_grid().data == OCCUPIED).sum()) > original_occupied
    finally:
        env.close()


def test_seeded_reset_restores_generated_world_after_injected_world(env):
    _, original_info = env.reset(seed=3)
    custom_world = generate_world("supermarket", 4)
    _, custom_info = env.reset(options={"world": custom_world})
    assert custom_info["world_id"] == custom_world.world_id
    assert custom_info["world_id"] != original_info["world_id"]

    _, restored_info = env.reset(seed=3)
    assert restored_info["world_id"] == original_info["world_id"]
