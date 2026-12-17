# SPDX-License-Identifier: Apache-2.0
"""World generation pipeline: recipe -> validate -> goal/instruction -> World.

Layouts are deterministic in (recipe, config, seed): retries draw fresh layouts
via the attempt counter, never from global random state. Mesh-asset references
also depend on the current manifest, resolved after copying the cached layout.
"""

from __future__ import annotations

import copy
from collections import OrderedDict
from dataclasses import replace

import waymark_sim
from waymark_sim.core.rng import config_hash, make_world_id, named_rng
from waymark_sim.core.types import World
from waymark_sim.gen.instructions import InstructionGenerator
from waymark_sim.gen.mesh_assets import choose_asset
from waymark_sim.gen.recipes import get_recipe
from waymark_sim.gen.validate import validate_world

MAX_ATTEMPTS = 10

# In-process cache of generated worlds, keyed by (recipe, seed, config hash).
# The layout is a pure function of those three, so revisiting a seed
# already seen this process (e.g. cycling a fixed pool of training seeds)
# skips shapely/rasterization/instruction-generation work entirely. Holds
# plain dataclasses/lists/tuples, not images, so a generous size is cheap.
_WORLD_CACHE_SIZE = 256
_world_cache: OrderedDict[tuple[str, int, str], World] = OrderedDict()


def clear_world_cache() -> None:
    """Drop all cached generated worlds (e.g. after editing a recipe in-process)."""
    _world_cache.clear()


class GenerationError(RuntimeError):
    pass


def generate_world(recipe: str, seed: int, config: dict | None = None) -> World:
    """Return an independent world, caching layout work by recipe/seed/config.

    Defaults are merged before hashing. Cached worlds are deep-copied before
    resolving mesh variants from the live manifest, so caller edits and asset
    downloads do not require rebuilding the deterministic layout.
    """
    recipe_fn, defaults = get_recipe(recipe)
    cfg = {**defaults, **(config or {})}

    cache_key = (recipe, seed, config_hash(cfg))
    cached = _world_cache.get(cache_key)
    if cached is not None:
        _world_cache.move_to_end(cache_key)
        # Always hand back an independent copy: World is a mutable dataclass
        # and "generate, then edit the World in Python" is a documented
        # workflow -- a caller's edit must never leak into the cache.
        world = copy.deepcopy(cached)
    else:
        world = _build_world(recipe, seed, cfg, recipe_fn)
        _world_cache[cache_key] = world
        if len(_world_cache) > _WORLD_CACHE_SIZE:
            _world_cache.popitem(last=False)
        world = copy.deepcopy(world)

    # Mesh-asset choice reads the live manifest (assets/meshes/manifest.yaml),
    # which is mutable independently of (recipe, seed, config) -- tests
    # monkeypatch it, and `pixi run fetch-assets` can add variants mid-session
    # -- so it's re-resolved on every call rather than trusted from the cache.
    # `choose_asset` is a cheap per-entity hash lookup, not layout work.
    world.entities = [
        replace(e, mesh_asset=choose_asset(e.category, e.id, seed)) for e in world.entities
    ]
    return world


def _build_world(recipe: str, seed: int, cfg: dict, recipe_fn) -> World:
    instr_gen = InstructionGenerator()
    primary_lang = cfg.get("lang", "en")
    if not isinstance(primary_lang, str) or primary_lang not in instr_gen.templates:
        raise GenerationError(f"unsupported instruction language: {primary_lang!r}")
    # reason -> attempts that failed with it, so a layout that fails the same way on every
    # attempt (a fixed world, an impossible config) reports one line instead of ten.
    failures: dict[str, list[int]] = {}

    for attempt in range(MAX_ATTEMPTS):
        world = recipe_fn(seed, cfg, attempt)
        failure = _finish_attempt(world, seed, cfg, attempt, instr_gen)
        if failure is not None:
            failures.setdefault(failure, []).append(attempt)
            continue

        world.world_id = make_world_id(recipe, seed, cfg)
        world.meta.update(retries=attempt, generator_version=waymark_sim.__version__)
        return world

    summary = "; ".join(
        f"{reason} (attempts {', '.join(map(str, attempts))})"
        for reason, attempts in failures.items()
    )
    raise GenerationError(f"{recipe} seed={seed} failed after {MAX_ATTEMPTS} attempts: {summary}")


def _finish_attempt(
    world: World, seed: int, cfg: dict, attempt: int, instr_gen: InstructionGenerator
) -> str | None:
    """Prune `world.goals` to the valid ones and attach an instruction, in place.

    Returns why the attempt must be retried, or None once the world is usable.
    """
    result = validate_world(world, resolution=cfg.get("map_resolution", 0.05))
    target_entity_id = cfg.get("instruction_target")
    if target_entity_id is not None and not any(
        world.goals[index].entity_id == target_entity_id for index in result.reachable_goal_indices
    ):
        return f"instruction target {target_entity_id} not reachable"
    if not result.ok:
        return "; ".join(result.reasons)

    world.goals = [world.goals[i] for i in result.reachable_goal_indices]
    instruction = instr_gen.generate(
        world,
        named_rng(seed, "instruction", attempt),
        primary_lang=cfg.get("lang", "en"),
        target_entity_id=target_entity_id,
    )
    if instruction is None:
        return "no unambiguous instruction"
    world.instruction = instruction
    return None
