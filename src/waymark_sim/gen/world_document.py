# SPDX-License-Identifier: Apache-2.0
"""Editable YAML world document: one fixed, seed-free World, written relative to the catalog.

A document is the hand-editable counterpart of the full world serialization.
Each entity carries an id, category, pose, either size or footprint, and the fields
that differ from its catalog category (assets/catalog/landmarks.yaml). Loading fills
the defaults back in. Goals and nav_graph_hint are never written: goals come from
landmarks, and the navigation graph falls back to the skeleton.

Loading registers the document as a seed-free recipe and goes through ``generate_world``, so
an edited document meets the same gate a recipe does (validation, unreachable-goal pruning,
instruction generation, ``choose_asset``). No RNG stream is drawn here and nothing is
rendered.

Entity geometry is a centred rectangle (``size``) or a simple local CCW ``footprint``.
``geom_overrides`` and ``z_offset`` remain unsupported and raise ``ValueError`` on export.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, fields
from functools import singledispatch
from numbers import Integral
from typing import Any, TypedDict, cast

import yaml
from shapely.geometry import box

from waymark_sim.core.types import (
    Entity,
    EntityFlags,
    GoalSpec,
    PolygonSpec,
    Pose,
    Region,
    Vec2,
    World,
)
from waymark_sim.gen.catalog import CategorySpec, default_catalog
from waymark_sim.gen.common import goal_in_front, navigable_from_entities, rect_footprint
from waymark_sim.gen.document_footprint import document_footprint, footprint_extent
from waymark_sim.gen.generate import GenerationError, generate_world
from waymark_sim.gen.recipes import available_recipes, register
from waymark_sim.gen.validate import validate_world

type YamlValue = str | int | float | bool | None | list[YamlValue] | dict[str, YamlValue]

DOCUMENT_RECIPE = "document"
DOCUMENT_CONFIG_KEY = "document"
# Config keys read outside a recipe (pipeline, env, renderer); a document carries them verbatim.
PIPELINE_CONFIG_KEYS = (
    "map_resolution",
    "lang",
    "outdoor",
    "lidar_range_max",
    "instruction_target",
)
_DEFAULT_FLAGS = asdict(EntityFlags())
# Every key the loader reads; anything else is a typo that would otherwise be dropped silently.
DOCUMENT_KEYS = frozenset(
    {"bounds", "spawn", "robot_radius", "regions", "entities", *PIPELINE_CONFIG_KEYS}
)
DOCUMENT_REQUIRED_KEYS = frozenset({"bounds", "spawn", "robot_radius", "entities"})
REGION_KEYS = frozenset({"id", "polygon", "names"})
REGION_REQUIRED_KEYS = frozenset({"id", "polygon"})
ENTITY_KEYS = frozenset(
    {
        "id",
        "category",
        "at",
        "size",
        "footprint",
        "height",
        "color_rgb",
        "texture",
        "names",
        "semantics",
        "landmark",
        "flags",
    }
)
ENTITY_REQUIRED_KEYS = frozenset({"id", "category", "at"})


# -- JSON Schema -----------------------------------------------------------------------------


_JsonSchema = TypedDict(
    "_JsonSchema",
    {
        "type": str | list[str],
        "items": "_JsonSchema",
        "minItems": int,
        "maxItems": int,
        "required": list[str],
        "additionalProperties": "bool | _JsonSchema",
        "properties": "dict[str, _JsonSchema]",
        "oneOf": "list[_JsonSchema]",
        "anyOf": "list[_JsonSchema]",
        "enum": list[str],
        "const": str,
        "description": str,
        "$ref": str,
    },
    total=False,
)


def document_json_schema() -> dict[str, Any]:
    """Draft 2020-12 syntax aid; layout validity still belongs to the generation gate."""
    catalog = default_catalog()
    definitions = _schema_definitions()
    definitions["entity"]["oneOf"] = [{"required": ["size"]}, {"required": ["footprint"]}]
    definitions["entity"]["properties"]["category"] = _category_schema(catalog.categories)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Waymark world document",
        "description": "Layout syntax only; load through generate_from_document for validation.",
        **_schema_object(_document_properties(), DOCUMENT_KEYS, DOCUMENT_REQUIRED_KEYS),
        "$defs": definitions,
    }


def _category_schema(categories: Mapping[str, CategorySpec]) -> _JsonSchema:
    return {
        "type": "string",
        "enum": list(categories),
        "oneOf": [
            {
                "const": key,
                "description": (
                    f"names={spec.names}; height={spec.height}; landmark={spec.landmark}"
                ),
            }
            for key, spec in categories.items()
        ],
    }


def _schema_object(
    properties: dict[str, _JsonSchema], allowed: frozenset[str], required: frozenset[str]
) -> _JsonSchema:
    # Fail on new loader keys rather than quietly publishing an incomplete schema.
    if set(properties) != allowed:
        raise ValueError(f"Schema properties differ from loader keys: {set(properties) ^ allowed}")
    return {
        "type": "object",
        "properties": properties,
        "required": sorted(required),
        "additionalProperties": False,
    }


def _number_array(length: int) -> _JsonSchema:
    return {"type": "array", "items": {"type": "number"}, "minItems": length, "maxItems": length}


def _document_properties() -> dict[str, _JsonSchema]:
    return {
        "bounds": _number_array(4),
        "spawn": _number_array(3),
        "robot_radius": {"type": "number"},
        "entities": {"type": "array", "items": {"$ref": "#/$defs/entity"}},
        "regions": {"type": "array", "items": {"$ref": "#/$defs/region"}},
        # Legacy pipeline values pass through verbatim; target ids are checked separately.
        **{key: {} for key in PIPELINE_CONFIG_KEYS},
        "instruction_target": {"type": "string"},
    }


def _entity_properties() -> dict[str, _JsonSchema]:
    return {
        "id": {"type": "string"},
        "category": {},
        "at": _number_array(3),
        "size": _number_array(2),
        "footprint": {"type": "array", "items": _number_array(2), "minItems": 3},
        "height": {"type": "number"},
        "color_rgb": {"anyOf": [_number_array(3), {"type": "null"}]},
        "texture": {"type": ["string", "null"]},
        "names": {"$ref": "#/$defs/names"},
        "semantics": {"type": "object"},
        "landmark": {"type": "boolean"},
        "flags": {"$ref": "#/$defs/flags"},
    }


def _schema_definitions() -> dict[str, _JsonSchema]:
    flag_properties: dict[str, _JsonSchema] = {
        field.name: {"type": "boolean"} for field in fields(EntityFlags)
    }
    region_properties: dict[str, _JsonSchema] = {
        "id": {"type": "string"},
        "names": {"$ref": "#/$defs/names"},
        "polygon": {"type": "array", "items": _number_array(2)},
    }
    return {
        "names": {"type": "object", "additionalProperties": {"type": "string"}},
        "flags": _schema_object(flag_properties, frozenset(flag_properties), frozenset()),
        "entity": _schema_object(_entity_properties(), ENTITY_KEYS, ENTITY_REQUIRED_KEYS),
        "region": _schema_object(region_properties, REGION_KEYS, REGION_REQUIRED_KEYS),
    }


# -- export ----------------------------------------------------------------------------------


def world_to_document(world: World) -> dict[str, YamlValue]:
    """The editable document for ``world``; goals, ids, meta and the hint are not written."""
    document: dict[str, YamlValue] = {
        "bounds": _plain(world.bounds),
        "spawn": _plain(world.spawn),
        "robot_radius": float(world.robot_radius),
    }
    document.update(
        {key: _plain(world.config[key]) for key in PIPELINE_CONFIG_KEYS if key in world.config}
    )
    document["regions"] = [_region_record(region) for region in world.regions]
    document["entities"] = [_entity_record(entity) for entity in world.entities]
    return document


def document_to_yaml(document: Mapping[str, YamlValue]) -> str:
    return yaml.dump(dict(document), Dumper=_DocumentDumper, sort_keys=False, allow_unicode=True)


def _region_record(region: Region) -> dict[str, YamlValue]:
    return {"id": region.id, "polygon": _plain(region.polygon), "names": _plain(region.names)}


def _entity_record(entity: Entity) -> dict[str, YamlValue]:
    record: dict[str, YamlValue] = {
        "id": entity.id,
        "category": entity.category,
        "at": _plain(entity.pose),
        **_entity_geometry(entity),
    }
    record.update(_catalog_overrides(entity))
    return record


def _entity_geometry(entity: Entity) -> dict[str, YamlValue]:
    if entity.geom_overrides or entity.z_offset:
        raise ValueError(f"{entity.id}: geom_overrides / z_offset are not expressible")
    vertices = document_footprint(entity.footprint, entity.id)
    size = footprint_extent(vertices)
    if vertices == rect_footprint(*size):
        return {"size": _plain(size)}
    return {"footprint": _plain(vertices)}


def rectangle_size(entity: Entity) -> tuple[float, float]:
    """(width, depth) of a centred axis-aligned rectangle; anything else is out of scope."""
    if entity.geom_overrides or entity.z_offset:
        raise ValueError(f"{entity.id}: geom_overrides / z_offset are not expressible")
    x_coordinates = [x for x, _ in entity.footprint]
    y_coordinates = [y for _, y in entity.footprint]
    size = (max(x_coordinates) - min(x_coordinates), max(y_coordinates) - min(y_coordinates))
    if tuple(entity.footprint) != rect_footprint(*size):
        raise ValueError(f"{entity.id}: footprint is not a centred rectangle")
    return size


def _catalog_overrides(entity: Entity) -> dict[str, YamlValue]:
    spec = default_catalog().spec(entity.category)
    candidates = {
        "height": (entity.height, spec.height),
        "color_rgb": (entity.color_rgb, spec.color_rgb),
        "texture": (entity.texture, spec.texture),
        "names": (entity.names, spec.names),
        "semantics": (entity.semantics, {}),
        "landmark": (entity.is_landmark, spec.landmark),
        "flags": (_changed_flags(entity.flags), {}),
    }
    return {key: _plain(value) for key, (value, default) in candidates.items() if value != default}


def _changed_flags(flags: EntityFlags) -> dict[str, bool]:
    return {name: value for name, value in asdict(flags).items() if value != _DEFAULT_FLAGS[name]}


@singledispatch
def _plain(value: Any) -> YamlValue:
    """Tuples and numpy scalars as the plain lists, ints and floats ``yaml.safe_load`` gives
    back; an integer stays an integer, so ``semantics`` values keep their type."""
    return float(value)


@_plain.register
def _plain_mapping(value: Mapping) -> YamlValue:
    return {str(key): _plain(item) for key, item in value.items()}


@_plain.register(tuple)
@_plain.register(list)
def _plain_sequence(value: Sequence) -> YamlValue:
    return [_plain(item) for item in value]


# bool is registered explicitly so it wins over Integral (bool is an int).
@_plain.register(bool)
@_plain.register(str)
@_plain.register(type(None))
def _plain_scalar(value: bool | str | None) -> YamlValue:
    return value


@_plain.register
def _plain_integer(value: Integral) -> YamlValue:
    return int(value)


class _DocumentDumper(yaml.SafeDumper):
    """Writes a list of scalars on one line (``at: [1.0, 2.0, 0.0]``), everything else as blocks."""


def _represent_list(dumper: yaml.SafeDumper, items: list) -> yaml.Node:
    scalars_only = all(not isinstance(item, (list, dict)) for item in items)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", items, flow_style=scalars_only)


_DocumentDumper.add_representer(list, _represent_list)


# -- load ------------------------------------------------------------------------------------


def document_errors(document: Mapping[str, Any]) -> list[str]:
    """Structural errors in a document whose required keys and shapes have been checked."""
    ids = [record["id"] for record in document["entities"]]
    duplicated = sorted({entity_id for entity_id in ids if ids.count(entity_id) > 1})
    errors = [f"duplicate entity id {entity_id!r}" for entity_id in duplicated]
    errors += [
        f"entity {record['id']!r}: size must be positive"
        for record in document["entities"]
        if "size" in record and min(float(length) for length in record["size"]) <= 0
    ]
    return errors


def document_from_yaml(text: str) -> dict[str, YamlValue]:
    document = yaml.safe_load(text)
    if not isinstance(document, dict):
        raise ValueError("a world document must be a YAML mapping at the top level")
    return cast(dict[str, YamlValue], document)


def generate_from_document(document: Mapping[str, Any], seed: int = 0) -> World:
    """The document's World after the ``generate_world`` gate; ``seed`` only picks mesh variants
    and the instruction, never the layout.

    A rejected layout raises ``GenerationError`` after a single validation.
    """
    if DOCUMENT_RECIPE not in available_recipes():
        register(DOCUMENT_RECIPE, {})(_build_from_config)
    # build_document_world checks the keys before _pipeline_config reads robot_radius, so a
    # misspelt or missing key is reported as such instead of surfacing as a bare KeyError.
    raw_world = build_document_world(document, seed)
    _reject_invalid_layout(raw_world, seed)
    config = {**_pipeline_config(document), DOCUMENT_CONFIG_KEY: dict(document)}
    return generate_world(DOCUMENT_RECIPE, seed, config)


def _reject_invalid_layout(raw_world: World, seed: int) -> None:
    # A document builds the same world on every attempt, so a layout validate_world rejects
    # would be rejected identically on all of generate_world's MAX_ATTEMPTS; only the
    # instruction draw varies by attempt, and that retry stays with generate_world.
    validation = validate_world(raw_world, resolution=raw_world.config.get("map_resolution", 0.05))
    reasons = list(validation.reasons)
    target = raw_world.config.get("instruction_target")
    if target is not None and not any(
        raw_world.goals[index].entity_id == target for index in validation.reachable_goal_indices
    ):
        reasons.append(f"instruction target {target} not reachable")
    if not validation.ok or reasons:
        raise GenerationError(
            f"{DOCUMENT_RECIPE} seed={seed} failed validation: {'; '.join(reasons)}"
        )


def build_document_world(document: Mapping[str, Any], seed: int = 0) -> World:
    """The raw, ungated World a document describes — what the recipe hands to the gate."""
    _check_keys(document, DOCUMENT_KEYS, DOCUMENT_REQUIRED_KEYS, "document")
    entities = [
        _entity_from_record(index, record) for index, record in enumerate(document["entities"])
    ]
    if "instruction_target" in document:
        target = document["instruction_target"]
        if not any(entity.id == target and entity.is_landmark for entity in entities):
            raise ValueError(f"instruction_target {target!r} must name a landmark entity")
    return World(
        schema_version=1,
        world_id="",
        recipe=DOCUMENT_RECIPE,
        seed=seed,
        config=_pipeline_config(document),
        bounds=_bounds(document["bounds"]),
        entities=entities,
        navigable=_navigable_within(document["bounds"], entities),
        regions=[
            _region_from_record(index, record)
            for index, record in enumerate(document.get("regions", []))
        ],
        spawn=_pose(document["spawn"]),
        goals=_landmark_goals(entities, float(document["robot_radius"])),
        robot_radius=float(document["robot_radius"]),
    )


def _navigable_within(bounds_values: Sequence[float], entities: list[Entity]) -> list[PolygonSpec]:
    return navigable_from_entities(box(*_bounds(bounds_values)), entities)


def _landmark_goals(entities: list[Entity], robot_radius: float) -> list[GoalSpec]:
    return [goal_in_front(entity, robot_radius) for entity in entities if entity.is_landmark]


def _build_from_config(seed: int, config: dict, attempt: int = 0) -> World:
    # A document is one fixed world: every attempt builds the same thing, and
    # generate_from_document has already rejected a layout that would fail validation.
    return build_document_world(config[DOCUMENT_CONFIG_KEY], seed)


def _pipeline_config(document: Mapping[str, Any]) -> dict[str, YamlValue]:
    config = {key: document[key] for key in PIPELINE_CONFIG_KEYS if key in document}
    return {"robot_radius": float(document["robot_radius"]), **config}


def _reject_unknown_keys(record: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    unknown = sorted(set(record) - allowed)
    if unknown:
        raise ValueError(
            f"{where}: unknown key(s) {unknown}; expected a subset of {sorted(allowed)}"
        )


def _reject_missing_keys(record: Mapping[str, Any], required: frozenset[str], where: str) -> None:
    missing = sorted(required - set(record))
    if missing:
        raise ValueError(f"{where}: missing required key(s) {missing}")


def _check_keys(
    record: Mapping[str, Any], allowed: frozenset[str], required: frozenset[str], where: str
) -> None:
    _reject_unknown_keys(record, allowed, where)
    _reject_missing_keys(record, required, where)


def _record_label(kind: str, index: int, record: Mapping[str, Any]) -> str:
    # A record whose id is the missing key can only be located by its position in the list.
    if "id" in record:
        return f"{kind} {record['id']!r}"
    return f"{kind} #{index}"


def _entity_from_record(index: int, record: Mapping[str, Any]) -> Entity:
    where = _record_label("entity", index, record)
    _check_keys(record, ENTITY_KEYS, ENTITY_REQUIRED_KEYS, where)
    flags = record.get("flags", {})
    _reject_unknown_keys(flags, frozenset(_DEFAULT_FLAGS), f"{where} flags")
    catalog = default_catalog()
    if record["category"] not in catalog.categories:
        raise ValueError(f"{where}: unknown category {record['category']!r}")
    spec = catalog.spec(record["category"])
    return Entity(
        id=record["id"],
        category=record["category"],
        pose=_pose(record["at"]),
        footprint=_record_footprint(record, where),
        height=float(record.get("height", spec.height)),
        names=dict(record.get("names", spec.names)),
        color_rgb=_colour(record.get("color_rgb", spec.color_rgb)),
        texture=record.get("texture", spec.texture),
        flags=EntityFlags(**{**_DEFAULT_FLAGS, **flags}),
        semantics=dict(record.get("semantics", {})),
        is_landmark=bool(record.get("landmark", spec.landmark)),
    )


def _record_footprint(record: Mapping[str, Any], where: str) -> tuple[Vec2, ...]:
    if ("size" in record) == ("footprint" in record):
        raise ValueError(f"{where}: exactly one of size or footprint is required")
    if "footprint" in record:
        return document_footprint(record["footprint"], where)
    return rect_footprint(*_size(record["size"], where))


def _region_from_record(index: int, record: Mapping[str, Any]) -> Region:
    _check_keys(record, REGION_KEYS, REGION_REQUIRED_KEYS, _record_label("region", index, record))
    polygon = tuple((float(x), float(y)) for x, y in record["polygon"])
    return Region(id=record["id"], polygon=polygon, names=dict(record.get("names", {})))


def _pose(values: Sequence[float]) -> Pose:
    x, y, yaw = (float(value) for value in values)
    return (x, y, yaw)


def _size(values: Any, where: str) -> tuple[float, float]:
    message = f"{where}: size must be [width, depth]"
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        raise ValueError(message)
    try:
        width, depth = (float(value) for value in values)
    except (TypeError, ValueError) as error:
        raise ValueError(message) from error
    return (width, depth)


def _bounds(values: Sequence[float]) -> tuple[float, float, float, float]:
    xmin, ymin, xmax, ymax = (float(value) for value in values)
    return (xmin, ymin, xmax, ymax)


def _colour(values: Sequence[float] | None) -> tuple[float, float, float] | None:
    if values is None:
        return None
    red, green, blue = (float(value) for value in values)
    return (red, green, blue)
