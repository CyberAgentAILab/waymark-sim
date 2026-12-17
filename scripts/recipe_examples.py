# SPDX-License-Identifier: Apache-2.0
"""Save a floor map, front-camera image and instruction for one seeded recipe."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PIL import Image

from waymark_sim.core.types import World
from waymark_sim.gen.generate import generate_world
from waymark_sim.gen.recipes import available_recipes
from waymark_sim.maps.floorplan import FloorMapRenderer
from waymark_sim.render.config import QUALITY_LEVELS, RenderConfig
from waymark_sim.render.renderer import Renderer


def save_recipe_example(recipe: str, seed: int, quality: str, output_root: Path) -> None:
    world = generate_world(recipe, seed)
    output_directory = output_root / recipe
    output_directory.mkdir(parents=True, exist_ok=True)
    floor_map = FloorMapRenderer(world, resolution=0.05, lang="en", draw_markers=True).render()
    Image.fromarray(floor_map.rgb).save(output_directory / "floor.png")
    configuration = RenderConfig(width=480, height=360, quality=quality)
    renderer = Renderer(world, configuration)
    try:
        front_image = renderer.camera_obs("front_rgb", np.asarray(world.spawn), world.goal)
        Image.fromarray(front_image).save(output_directory / "front.png")
    finally:
        renderer.close()
    write_example_record(world, configuration, output_directory)
    print(f"{world.world_id}: {world.instruction.texts}")


def write_example_record(world: World, configuration: RenderConfig, output_directory: Path) -> None:
    record = {
        "recipe": world.recipe,
        "seed": world.seed,
        "world_id": world.world_id,
        "instruction": world.instruction.texts,
        "render_config": asdict(configuration),
        "map_resolution": 0.05,
    }
    (output_directory / "example.json").write_text(json.dumps(record, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", choices=available_recipes(), default="supermarket")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--quality", choices=QUALITY_LEVELS, default="fast")
    parser.add_argument("--out", type=Path, default=Path("out/recipe-examples"))
    arguments = parser.parse_args()
    save_recipe_example(arguments.recipe, arguments.seed, arguments.quality, arguments.out)


if __name__ == "__main__":
    main()
