# Rendering

The timings, image comparisons and asset sizes below are historical development
measurements, not measurements repeated for this documentation.
They depend on hardware, downloaded assets and the measured revision.

Camera fields and their defaults are listed in the [Configuration reference](configuration.md#rendering).

## Photorealism — lighting, shadows and render-time architecture {#photorealism}

Lighting, shadows and architecture are **render-time only**: they do not change
entities, the serialized world, occupancy grid, nav graph or floor map
(`tests/test_determinism.py`, `tests/test_architecture.py`). Choose a
[quality preset](#quality-presets) for the required cost; the layers below explain
what appears in the image.

- **Per-recipe lighting** (`render/lighting.py`, GL-free): a key sun and
  three sky fills (one overhead, two lateral) replace flat `ambient = 0.42`.
  Up to four indoor point lights sit beneath emissive panels. The offscreen
  renderer and viser share the rig. `_INDOOR_PROFILES` sets fill, fixture colour
  and intensity, ambient tint and viewer environment map: warm retail by default,
  cool neutral hospital lighting, or restaurant pendants at 7&nbsp;cd / ~2700&nbsp;K.
  The restaurant ceiling is 3.1&nbsp;m, 0.1&nbsp;m above its 3.0&nbsp;m walls.
  `_FIXTURE_LAYOUT` places one light in its kitchen and three over the dining
  floor, avoiding the solid back-of-house block.
- **Directional shadow maps** (`RenderFlags.SHADOWS_DIRECTIONAL`). Contact
  shadows are the single largest realism gain; without them every object floats.
- **Render-time architecture** (`render/architecture.py`): an indoor ceiling
  tiled at 4&nbsp;m with lit fixture panels and skirting boards and cornices on every wall.
  Keys are namespaced under `_arch/`, which entity ids can never collide with.
- **Facade geometry** (`render/facade.py`): plinths, glazing, projecting
  mullions, off-centre doorways, windows, sills, lintels, spandrels and parapets
  give depth to 17 mall storefronts, 15 plaza buildings and 10 hospital rooms.
  See [facade constraints](#facade-notes) for sign clearance and solid prisms.
- **Parametric fixtures** (`render/fixtures.py`) for
  `shelf`, `fridge_case`, `checkout`,
  `service_counter`, `cart_area`, `vending_machine`,
  `atm`, the hospital's beam-mounted `waiting_bench` and the
  restaurant's `dining_table`, `counter_seating`,
  `range_line`, `dish_station` and `door`
  — built, not downloaded, because Poly Haven's whole model index contains
  no supermarket gondola, fridge case or vending machine, and the nearest matches
  (industrial racking) are both wrong and *empty*. A builder reads the footprint and
  lays out uprights, a back panel, shelf boards with front lips, a kick plate, glass doors
  and a lit interior. Unlike a facade these *replace* the prism, so the volume is
  genuinely hollow and an interior behind glass is visible.
  <br>The two restaurant fixtures are furniture *clusters* rather than single objects:
  the footprint is the table plus the chairs tucked around it, and the builder draws the
  chairs inside it. That is the honest arrangement, because the chairs are exactly what a
  robot hits — modelling them as separate entities would spray dozens of unnameable
  collidables into the occupancy grid, and modelling a bare table would show the camera
  something the LiDAR cannot see. It is also why `dining_table.height` is
  0.92&nbsp;m: the entity height is the *chair back*, the tallest part, while the top
  sits at a fixed 0.74&nbsp;m of its own. Seat count is read off the footprint rather than
  passed in — the faces parallel to the long axis carry one chair per
  `SEAT_PITCH`, the ends carry one apiece once the short axis is wide enough —
  so a recipe orders a two-, four- or six-top by choosing a footprint, and the containment
  arithmetic holds at every size in between rather than only at the three that ship.
  <br>The restaurant's kitchen is **open**: there is no wall between it and the
  dining room, only a 14&nbsp;m pass counter, so the cook line, the hood and the two
  stainless islands are all in frame. A single gap at the counter's east end is the staff
  entry, which is what keeps the kitchen the world's only **dead end** — the one place a
  plan has to commit to going in and backing out — without a door to model. Back of house
  is a solid block rather than rooms, with three `door` entities on its face
  carrying **STAFF ROOM** / **MEN'S RESTROOM** / **WOMEN'S RESTROOM** plaques.
  What a diner needs is not a modelled toilet but an answer to "where is it", and the
  block being solid is what stops sixty square metres of unreachable floor opening behind
  those doors. A door leaf *protrudes* 0.22&nbsp;m from the block for the same reason
  facade glazing does — geometry set back inside a solid prism is never seen — and the
  depth is guarded at 0.20&nbsp;m because `fixture_meshes` refuses a footprint
  thinner than that, so a shallower reveal would silently render as a plank.
  <br>The same trick puts the extractor hood on a cook line: `range_line`
  declares its *canopy top* as the entity height, so the hood is legal under the
  "a fixture never draws above its own height" rule with no overhang and no second entity,
  the footprint stays the range's own (which is solid anyway), and because
  `range_line` is not a `STRUCTURE_CATEGORIES` the world's ceiling
  plane does not move. Its canopy carries a *downward* emissive pane —
  `_fridge_case`'s trick turned to face the floor. pyrender caps the scene at
  four point lights and the dining floor takes three, so the whole kitchen is lit by one
  pendant; the pane is what puts light on the hob itself without asking for a fifth.
- **The robot itself** (`render/robot.py`) — an indoor delivery / guidance
  service machine, built for the same reason the fixtures are: there is no CC0 photoscan of
  one. Fourteen parts merged by finish into **five primitives**: a recessed plinth under a
  rubber bumper, a low 2D-scanner slot between steel bezels, a wraparound dark-glass sensor
  band, a curved screen and brow let into the shell, a rear vent panel, a lit status seam at
  the waist and a domed crown, ~1&nbsp;m tall on a Ø0.60&nbsp;m base. Two numbers are
  load-bearing rather than styling, and both are tested. The **bumper ring sits at exactly
  `World.robot_radius`**, so the rendered silhouette *is* the circle the
  collision checker and the planner treat as solid — anything wider would be an obstacle the
  camera shows and the LiDAR does not. And the **sensor band brackets
  `RenderConfig.camera_height`**: the ego camera sits inside the shell, behind
  that band, which is why `front_rgb` / `goal_rgb` hide the robot while
  `third_rgb` / `topdown_rgb` show it. It is the one item on this list
  **not** gated on the quality preset — `third_rgb` is a training observation at
  `fast` too. The screen and brow are ring sectors rather than slabs: at
  Ø0.60&nbsp;m a tablet standing proud of the shell would swing its corners past the collision
  radius. The status seam is cyan, not blue, because the ACES curve swings a saturated blue
  toward magenta.
  <br>The **shell colour is chosen per world from the floor's own measured luminance**
  (`robot.shell_rgb`), not from the recipe name — a recipe rule would become a lie
  the first time a floor variant was added, and the floor is a seeded choice among photo
  variants. A pale machine on a pale supermarket tile has no silhouette in
  `third_rgb` at all, so this is the observation being readable rather than a
  matter of taste: measured floors run 0.86–0.97 (supermarket), 0.54–0.68 (mall),
  0.54–0.61 (plaza) and 0.86 (the hospital's clinical tile), against which the pale shell at
  0.92 separates by as little as **0.05**. Two shells are offered — the pale one and a
  deep teal — and the one that contrasts *more* wins, which lifts the worst case across every recipe and seed to
  **0.38**. Picking the better of two beats thresholding precisely because it needs no
  tuned constant and so holds for floors nobody has measured yet: a threshold placed in
  today's gap left the 0.68 mall floor at 0.24. Both renderers read the colour off the same
  `ground_mesh` they are about to draw, so the browser and the offscreen render can
  never disagree, and the choice is identical at `fast` and `high`.
- **Set dressing** (`render/dressing.py`, keys under `_dress/`):
  boxed goods along every shelf deck, stock behind the fridge doors, baskets on the counter,
  blooms on a flower bed. An empty supermarket is the wrong image to train on. Every rule
  places items *inside the host's own footprint*, which the host already occupies —
  that containment is the entire reason none of it needs to be an `Entity`, and
  it is asserted per-vertex in `tests/test_dressing.py`.
  <br>The heights are the other half of the contract, and the containment test cannot see
  them: a rule that reads `entity.height` where the *fixture* put its
  worktop lower lays stock in mid-air and passes every XY check there is. That is what
  happened when a prep island — which declares 1.10&nbsp;m but tops out at 0.95 — was
  dressed as a customer counter, floating its containers 0.19&nbsp;m clear of the steel.
  So `fixtures` exports the deck heights (`shelf_board_heights`,
  `prep_top_height`) and `dressing` reads them, which is the same reason the
  shelf rule has never had this problem.
- **Floor clutter as real entities**: bins, fire hydrants and wet-floor signs
  (`gen/common.py::place_clutter`). These stand in open floor where the robot can
  hit them, so — unlike dressing — they must be entities: something the camera shows and the
  LiDAR does not is a sim-to-real defect, not a purity concern. They draw from a dedicated
  `named_rng(seed, "clutter", attempt)` substream, which is what makes them purely
  additive: no existing entity, spawn or goal moves on any seed (a tested invariant).
- **Photoscanned meshes fitted to the footprint** (`render/assets.py`): a CC0
  GLB replaces the extruded prism for plants, planters, trees, statues, benches, lamps and the
  floor clutter, scaled to agree with the 2D polygon the planner treats as solid — because
  something the camera shows at a different size from what the LiDAR reports is a sim-to-real
  defect. Two things make that agreement non-trivial and both are measured rather than
  assumed: `entity.height` is a *semantic* height (a bench's 0.45&nbsp;m is its
  seat) and must not shrink the mesh in xy, and a Poly Haven download is often a showcase
  *scene* of several copies rather than one object. See
  [how a mesh meets its footprint](getting-started.md#asset-fit) and the
  [notes](#photorealism) below.
- **Photo PBR materials** (`render/materials.py`, `assets/textures/`):
  CC0 map sets from [ambientCG](https://ambientcg.com) — base colour, normal and
  ambient occlusion — across 14 slots covering floors, walls, pillars, paths, storefront and
  building cladding, kiosks, info boards, promo bins, fountains and the ceiling, with a
  per-category `SurfaceFinish` so a stainless checkout, a fridge door and a
  plaster wall stop shading identically. A slot may be **refined per recipe** as
  `<category>/<recipe>`, which wins over the bare category for that
  recipe only — a category that several recipes share is the one place a material choice
  would otherwise have to be settled globally, and dropping a variant to suit one recipe
  costs every other recipe its variety. `store/hospital` is the one shipped
  refinement: a hospital department room is a `store` entity, and the mall's
  concrete cladding is the wrong material for it, but deleting that variant would have cost
  the mall the variety it was added for. Photos *replace* the flat colour except where
  identity depends on it: the four categories the instruction generator names by colour,
  plus `store`/`building`, whose genre palette is tinted in after the
  photo's own hue *and value* are neutralised to a fixed mean — keeping each photo's own
  brightness let the photo, not the palette, decide how light one named colour came out, and
  a slot's variants spread over 93–189/255 under a single tint.
- **Realistic colour** (`gen/recipes/palettes.py`). The old storefronts were
  a spread of pastels — every shop a different high-value, medium-saturation hue — which is
  the strongest toy cue a mall render has. Real retail is not built that way, so cladding is
  now a low-chroma building material and the brand hue moved to the fascia, where a sign band
  carries it and `render/signs.py` reads it back for the sign plate.
- **ACES tone mapping** (`render/shaders/`). Stock pyrender gamma-encodes and
  clamps, so a sunlit wall or a specular streak clips flat to 255. Measured on a lit white
  box: 18.8% of the frame clipped before, 0.01% after.
- **A composited outdoor sky** (`render/sky.py`): a zenith-to-horizon
  gradient, seeded clouds, a distant skyline, depth-based aerial perspective, a below-horizon haze band (the ground quad is finite) and a soft sun disc at the
  rig's own sun direction, blended in numpy over an RGBA render. **Not** a dome mesh —
  pyrender renders every visible mesh into the shadow map, so a dome enclosing the world would
  put the whole world in shadow, and `is_visible = False` would drop it from the
  colour pass too. MSAA gives fractional alpha on silhouettes and the scene is cleared to
  *transparent black*, so the buffer comes back premultiplied and a straight
  `over` is exact at edges instead of leaving a halo of the old flat blue — with a
  fallback to `depth == 0` on the platforms where pyrender drops
  `RenderFlags.RGBA` (every `osmesa` one, which is also where it renders
  without multisampling, so nothing is lost).
  Composited before the fisheye remap, so the sky bends with the lens. The sky is
  low-frequency, so it is computed at *output* resolution in float32 and upsampled to
  the supersampled buffer — measured, that took a high plaza frame from 288&nbsp;ms to
  151&nbsp;ms with no visible change.

### Two constraints shape the facade {#facade-notes}

- **Glazing stands proud of the face, never recessed into it.** An entity is a solid
  extruded prism with no opening cut in it, so a pane set back from the face is simply inside
  the volume and invisible — measured: the first version recessed the glass 0.25&nbsp;m and
  rendered nothing but its own mullions. Depth comes instead from the frame standing
  *further forward* than the glass, which is what a real curtain wall does anyway, and
  the gap is what lets a mullion cast a line across the pane. The lit interior is the pane's
  own `emissiveTexture` for the same reason: anything behind opaque glass is
  never seen.
- **The facade is laid out around the sign boards.** `signs.py` mounts boards
  on the same face and a storefront is only 4&nbsp;m tall, so rather than fight for the space
  the facade reads `sign_reservations()` — which returns each board's height range
  *and* its half-width — and works around it: the high board *is* the fascia, the
  hood sits immediately above it, and the doorway is pushed sideways past the waist board.
  Without the half-width, a narrow shopfront put its door straight through its own sign.
  <br>The clearance has to cover the *frame*, not just the glass.
  `_glazed_band` draws its head and cill 0.10&nbsp;m past the band it is handed,
  so `_free_band` shrinks by `BAND_MARGIN + FRAME_OVERHANG` — reserving
  only the margin puts the frame back on the sign the margin just cleared. This is a
  *vertical* clearance and `_free_band` reasons purely about z, so it applies
  to every facade whose glazing abuts a reserved band: measured over three seeds it moves
  29–39% of facade vertices by up to 0.10&nbsp;m on **every** storefront and building in
  the mall, plaza and hospital, leaving primitive counts and outer bounds unchanged.
  <br>The *horizontal* failure is a different one and is unreached today: a jamb corner
  falls inside the board's half-width only once the frontage drops under about 4.2&nbsp;m,
  and the narrowest frontage any recipe places is the hospital's 5.90&nbsp;m department room.
  That is why the recipe-level test cannot fire on it and `_free_band` is pinned
  directly instead.

Draw calls are the third constraint and the one that decides whether any of this is
affordable: emitted one mesh per box a building is ~90 primitives and a plaza has 15 of
them. Everything is merged by material — `render/prims.py::merge` /
`merge_shaded` / `textured_quads` — down to **2 primitives per
facade** and **≤ 6 per fixture**, both pinned by tests.

!!! warning "pyrender constraints that shape the rig"
    All measured against 0.1.45 and documented in the modules that depend on them:

    - `MAX_N_LIGHTS = 4`. Over the cap, lights are chosen **per mesh node**,
      not per fragment, so a fifth ceiling fixture would pop entity-by-entity and the single
      ground quad would resolve one lighting solution for the whole floor. Hence four
      fixtures, and hence the ceiling is tiled rather than one quad.
    - `PointLight._get_shadow_camera` raises, so `SHADOWS_POINT` is
      never passed and an upward bounce light is impossible — the floor bounce is folded into
      the ambient tint instead.
    - The shadow map size must be patched at **both** import sites
      (`_gl.SHADOW_MAP_PX`); setting only one silently disables shadows. The stock
      2048&nbsp;px leaves acne tens of metres from the caster at plaza scale.
    - The stock shadow *frustum* is the only one that works. `shadow_calc`
      guards `light_coords.z > 1` and nothing else, so a fragment outside the
      frustum's xy footprint samples a wrapped texel and reads as shadowed — tightening
      `xmag` deletes the real shadow and paints a blotch in the corner.
    - **Normal maps do nothing in pyrender.** Its sampling block ends in a literal
      `return n; // TODO NORMAL MAPPING` and wants a TANGENT vertex buffer trimesh
      never produces; measured, adding or removing the map moves the plaza ground by 0.1/255.
      We author them anyway because viser ships the material through a GLB into three.js, which
      does real normal mapping. The *occlusion* map is the one that changes the offscreen
      render — and the one the browser must not receive: three.js silently skips a mesh whose
      material carries an occlusion map while a shadow-casting directional light is in the
      scene, so the entities that drew an AO-mapped photo variant rendered as nothing in the
      viewer — and so did the whole floor on every recipe whose ground photo ships one, with
      no console error either time. It takes a real GPU to reproduce; software WebGL draws
      both. `viz/viser_app.py::browser_payload` assembles everything the viewer
      uploads in one place and strips the map there, which leaves each renderer using the map
      the other ignores.
    - No `metallicRoughnessTexture`, ever: pyrender reads `mr.r` as
      roughness and `mr.g` as metallic; the glTF spec and three.js read green and
      blue. No single packing satisfies both, so roughness and metallic stay scalar. This
      binds **downloaded GLBs too**, which is where it was being violated: Poly Haven ships
      the standard ORM packing, so every photoscan was rendering with its occlusion map as
      roughness and its roughness map as metallic — measured, plaza tree bark with a green mean
      of 198/255 came out 78% metallic. `render/assets.py` now strips the packed map
      and substitutes the category scalars.
    - Only `emissiveFactor = 1.0` survives *on its own*: the shader adds
      `emissive * emissive_factor` where `emissive` already *is* the
      factor, so any fractional value comes out squared. Bind an
      `emissiveTexture` and the same double-apply lands on
      `texel × factor²`, so `[1, 1, 1]` reproduces the authored image
      exactly — which is what makes shop-window and fridge interiors possible at all.
    - Poly Haven serves the geometry `.bin` from its **highest**-resolution
      folder whatever texture resolution you request, and offers no low-poly variant.
      `scripts/fetch_assets.py::_decimate` caps every asset at
      `MAX_ASSET_TRIS` on download; before it, `pine_tree_01` shipped
      17.2&nbsp;million triangles in a 779&nbsp;MB GLB and the mesh directory was 1.1&nbsp;GB
      (now 48&nbsp;MB). The pin is over the *source* bytes, so changing the budget never
      invalidates a hash.
    - **A Poly Haven "model" is often a scene, not an object.** Five of the 24 variants
      stage two to six copies of the thing they are named after, and the AABB of the whole
      scene is not the object's: `metal_trash_can` is two cans (1.78&nbsp;m),
      `fire_hydrant` two hydrants (0.87&nbsp;m), `pachira_aquatica_01`
      four plants (6.87&nbsp;m), `calathea_orbifolia_01` five (2.49&nbsp;m) and
      `modular_street_seating` several seating modules (4.34&nbsp;m). Fitted whole,
      a 0.5&nbsp;×&nbsp;0.5&nbsp;m plant footprint rendered an **0.085&nbsp;m** smear of five
      calatheas. `single_instance: true` crops the load to the largest
      xy-overlap-connected cluster, which also halves the triangle count. It is opt-in because
      the clustering is a heuristic: it cannot split `pine_tree_01`, whose two
      canopies overlap in xy, and applied blindly it could separate a lamp head from its pole.
      `Trimesh.split()` is unusable for it — every component copy drags a full
      `TextureVisuals` and its image, and the process is OOM-killed — so the crop
      masks faces in place, which keeps UVs and materials intact.
      <br>**A copy is not always one cluster.** `modular_street_seating` is two
      seating decks sharing a set of pillars, and a deck never touches a pillar's xy box, so
      the crop kept the deck alone and the base-at-`z=0` shift laid a bench-shaped
      plate flat on the floor. The largest cluster therefore absorbs the ground-reaching
      clusters holding it up, dilating by *its own float height* rather than by a tuned
      constant — that is exactly the reach a support must have, and it separates by a wide
      margin (the pillar under the deck is 0.048&nbsp;m away; the next ground-reaching cluster
      is 2.368&nbsp;m). If the result would still float, the crop is refused and the whole
      scene is kept, because a silent flattening is worse than no crop.
    - The shader fork must be a whole directory — the shadow pass loads
      `mesh_depth.*` from the same `shader_dir`. Everything except
      `mesh.frag` is byte-identical to upstream and a test says so, which turns a
      pyrender upgrade into a failing test rather than a silently stale fork. pyrender is
      pinned to `==0.1.45` for the same reason.

### Quality presets

The two presets differ in *cost*, not in intent: both use the same rig and materials,
so a policy trained on `fast` observations sees the world it would see at
`high`. Select with `RenderConfig(quality=…)`, `make_env(quality=…)`
or `--quality` on `run_sim.py` / `render_preview.py`.

| | `fast` | `high` (default) |
|---|---|---|
| supersampling | 1× | 3× rendered, box-filtered down |
| shadows | off | directional, 4096&nbsp;px |
| ceiling fixtures | 0 | 4 |
| procedural texture resolution | 256 / 512&nbsp;px | 1024 / 2048&nbsp;px |
| `photo_texture_px` | 512&nbsp;px, normal/AO dropped | source resolution (2K floors) |
| `fixtures` | off (plain prism) | parametric retail fixtures |
| `dressing` | off | stock, produce, blooms |
| `architecture` | off | ceiling · trim · facades |
| tone mapping | gamma only | ACES |
| outdoor sky | flat colour | gradient + sun + clouds + skyline + fog |
| `front_rgb` at 320×240 | 25–45&nbsp;ms | 150–230&nbsp;ms |

Floor clutter is the one thing on this page that is *not* render-time only: bins,
hydrants and wet-floor signs are real entities, so they are present at every quality level
and in the occupancy grid. That is exactly the point of them.

### Texture scale

Procedural textures carry a physical **metres per tile**
(`textures.TEXTURE_TILE_M`) derived from each generator's internal grid, so brick
courses and facade windows come out at their real size. `None` means "one tile
spans the object", which is correct only for patterns that are a *layout* of the object
(shelf boards, a vending machine's front, a wall's skirting) rather than a repeating
material.
