<!-- translation-source: 5e8191e561438056386022869e0ab1ed148e23d1 -->
<!-- translation-source-sha256: b1bde3595fe6d79e9c220d84f02a3bae63a33bcc51cc0eb9f78b936e46ccce26 -->
# レシピの追加 {#adding-a-recipe}

レシピは `(seed, config, attempt)` を `World` に変換する 1 つの Python 関数です。検証、指示、占有グリッド、nav graph、フロアマップ、描画はすべて、その `World` から変更不要のコードで導出されます。このページでは 6 つ目を追加する手順を説明します。同梱の `supermarket` が最小の完全な例、`restaurant` が全オプション層を使う例です。
{ .lead }

!!! note
    以下の全手順は一時的なレシピを作り、記載どおりに登録し、`available_recipes()` でパラメーター化したテストを実行して確認しました。初稿の誤り 2 件も該当箇所に明記しています。床上障害物を置かないレシピは**テストに失敗**し、mypy の許可リストにないモジュールは**型チェックを黙って通過**します。

## 契約 {#the-contract}

レシピモジュールは `gen/recipes/<name>.py` に置き、ビルダーを 1 つ登録します。

```python
from waymark_sim.core.types import World
from waymark_sim.gen.recipes import register

DEFAULTS = {...}                       # every knob the layout reads, with its default

@register("<name>", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World: ...
```

`generate_world(recipe, seed, config)` は `DEFAULTS` に `config` を上書きマージして `build` に渡すため、関数から宣言済みの全キーが見えます。登録は import 時に行うので、`gen/recipes/__init__.py` 末尾の import リストにもモジュール名が必要です。それまでは `get_recipe` が `KeyError` を出し、他の処理から存在が認識されません。

### レシピが埋める項目と空のままにする項目 {#what-the-recipe-fills-and-what-it-leaves-blank}

| `World` フィールド | 設定元 | 注意点 |
|---|---|---|
| `schema_version` | レシピ | 常に `1` |
| `recipe` · `seed` · `config` | レシピ | 登録名、渡されたシード、`dict(cfg)`。マージした設定をコピーし、パイプラインへの参照ではなくワールド自身が保持 |
| `bounds` | レシピ | `(xmin, ymin, xmax, ymax)`。同梱レシピはすべて `(0, 0, width, depth)` |
| `entities` | レシピ | 壁、設備、ランドマーク、障害物。それぞれローカル座標系のフットプリントポリゴンと姿勢 |
| `navigable` | レシピ | `PolygonSpec` で表す自由空間。`navigable_from_entities(interior, entities)` が内側ポリゴンから全衝突フットプリントを除く |
| `regions` | レシピ | 指示とフロアマップ用の名前付き領域。衝突、LiDAR、グリッドには使わない |
| `spawn` | レシピ | `(x, y, yaw)`。ロボット半径で膨張後も自由空間内に置く。障害物配置**前**に `random_free_pose(interior, entities, rng_spawn, robot_radius)` で抽選し、障害物の `avoid` に渡す |
| `goals` | レシピ | 候補目的地ごとに `entity_id` を持つ `GoalSpec`。`goal_in_front(entity, robot_radius)` がランドマークから作成。後段で到達可能なものに**絞る** |
| `robot_radius` | レシピ | `cfg["robot_radius"]` を渡す。環境はワールドから読み取る |
| `nav_graph_hint` | レシピ、任意 | 分岐ノードと直線辺の `GraphSpec`。`None` ならスケルトン代替（[任意の層](#recipe-optional)） |
| `world_id` | `generate_world` | `""` を渡す。`<recipe>-<seed, 6 digits>-<8 hex chars of the config hash>`（例: `room-000000-8be6d21f`）になる |
| `instruction` | `generate_world` | 未設定にする |
| `Entity.mesh_asset` | `generate_world` | 全エンティティで未設定。決定的な後処理がカテゴリ別のマニフェスト variant を割り当てる |
| `meta` | `generate_world` | `retries` と `generator_version` を追加 |

### パイプラインが前提とする規則 {#rules-the-pipeline-relies-on}

- **乱数は `named_rng(seed, "<stream>", attempt)` からのみ抽選**します。グローバル生成器や全用途共通のストリームは使いません。`"semantics"`、`"spawn"`、`"clutter"` のように関心事ごとの名前にすると、あるストリームで抽選を増やしても別のものは動きません。「障害物は追加のみ」のテストはこの独立性を測ります。`attempt` はシードの純粋関数を保ちながら再試行で別配置を得る仕組みです。
- **ローカル `+x` がエンティティの正面**です。`goal_in_front` は `+x` 軸沿いにゴールを置きエンティティへ向けます。開口側が `+x` でないランドマークではゴールが壁内になります。
- **不可能な設定は明示的に失敗**させます。通路の最小幅や部屋名の数など構築上の不変条件を確認し、配置前に `ValueError` を出してください。黙って不正配置を作ると 10 回再試行され、全試行の失敗理由 1 件を示す `GenerationError` になります。
- **ランドマークは指示の語彙**です。`is_landmark=True` はゴール候補で、指示から名前を参照できます。`names` は `en` / `ja` の表示名、`semantics["color"]` はカタログの `color_choices` のキーを持ちます。障害物、壁、目的地でない家具は `is_landmark=False` にします。
- **床上障害物を配置**します。専用 `"clutter"` ストリームで `place_clutter` を呼び、レシピ固有の `(category, width, depth, height)`、ホストカテゴリ、避けるゴール姿勢を渡します。これは必須です。`test_recipes.py` は全登録レシピの seed 0 に、衝突し LiDAR に見え、ゴールでない障害物があることを検査します。本ガイド初回試行もここで失敗しました。
- **レシピ外で読む設定キー**：パイプラインは `robot_radius`、`map_resolution`（占有グリッドのセル寸法。環境のフロアマップは別の `WaymarkEnv(floor_map_resolution=…)` 引数を使用）、`lang`（指示の主言語）を読みます。慣例として `n_clutter` を使い、`outdoor` は空・霧・天井なしに切り替え、`lidar_range_max` は既定の 12 m を上書き（plaza は 30）します。すべてレシピ名ではなく `world.config` から読むため、新規レシピは必要なものを `DEFAULTS` に宣言するだけです。

## 後段の処理 {#what-happens-downstream}

`gen/generate.py` は全レシピに同じループを最大 `MAX_ATTEMPTS = 10` 回適用します。

1. **構築**：`build(seed, cfg, attempt)`。
2. **検証**（`gen/validate.py`）：`map_resolution` でラスタライズし `robot_radius + 0.05` で膨張。初期位置が自由空間内で、自由セルの **90%** 以上に到達可能であることを要求します。ゴールは追加の `GOAL_CLEARANCE_MARGIN` 0.15 m を確保して到達可能なものだけ残し、追従制御が入れない隙間を除きます。さらに初期位置からの A* 経路が `MIN_START_GOAL_PATH_LENGTH`（3 m）以上のものだけ残し、自明に短いエピソードを除きます。失敗すると `attempt + 1` で再試行します。
3. **指示**（`gen/instructions.py`）：残ったゴールをシャッフルし、ランドマークを曖昧さなく参照できる最初のものを選びます。名前単独、名前と色、領域付近の名前、別の一意名ランドマークの隣という参照を使います。同じ自販機 2 台に色・近い領域・区別できる隣接物がないと指示を作れず再試行します。配置に不要でも領域、色候補、多様な名前を用意する意義はここにあります。
4. **アセット**：`choose_asset(category, entity_id, seed)` がマニフェストに対応する全エンティティへ variant を割り当てます。RNG ストリームは消費しません。
5. **識別情報**：`world_id` と `meta` を設定して返します。以降のグリッド、nav graph、フロアマップ、描画は環境が必要時に導出します。

nav graph（`maps/navgraph.py`）は `nav_graph_hint` があればそのまま使い、なければ膨張した自由空間をスケルトン化します。どちらも各ゴールに `landmark_front` ノードを付け、直線が自由なら直線辺、そうでなければグリッド A* で最寄りノードへ接続し、各辺に長さと `min_width`（元のグリッド上でサンプリングした中心から障害物までの距離の最小値の2倍）を記録します。この近似幅は辺の衝突安全性を検証しません。hint の辺自体は修復せず転記します。シード依存障害物を通る辺は hint のバグなので、同梱レシピは全構造位置を設定の純粋関数にしています。

## 最小レシピ {#a-minimal-recipe}

以下はチェックリスト検証に使った一時レシピで、そのまま実行できます。`room` として登録すると `ruff`、生成、自動追従テストを通過します。使うのは `core/types.py` のフィールド名と `gen/common.py` のヘルパーだけで、数値は仮のものです。

```python
from shapely.geometry import box

from waymark_sim.core.rng import named_rng
from waymark_sim.core.types import Entity, Region, World
from waymark_sim.gen.catalog import default_catalog
from waymark_sim.gen.common import (
    box_entity,
    goal_in_front,
    navigable_from_entities,
    perimeter_walls,
    place_clutter,
    random_free_pose,
)
from waymark_sim.gen.recipes import register

DEFAULTS = {
    "width": 12.0,
    "depth": 8.0,
    "n_vending": 2,
    "n_clutter": 2,
    "robot_radius": 0.30,
    "map_resolution": 0.05,
    "lang": "en",
}


@register("room", DEFAULTS)
def build(seed: int, cfg: dict, attempt: int = 0) -> World:
    rng_semantics = named_rng(seed, "semantics", attempt)  # one stream per concern
    rng_spawn = named_rng(seed, "spawn", attempt)
    rng_clutter = named_rng(seed, "clutter", attempt)
    catalog = default_catalog()
    width, depth, robot_radius = cfg["width"], cfg["depth"], cfg["robot_radius"]

    wall = catalog.spec("wall")
    entities: list[Entity] = perimeter_walls(
        (0.0, 0.0, width, depth), height=wall.height, color_rgb=wall.color_rgb, texture=wall.texture
    )
    vending = catalog.spec("vending_machine")
    colours = rng_semantics.choice(len(vending.color_choices), size=cfg["n_vending"], replace=False)
    for index, colour_index in enumerate(colours):
        choice = vending.color_choices[int(colour_index)]
        entities.append(
            box_entity(
                f"vending_{index}",
                "vending_machine",
                (width - 1.0, 2.0 + 2.0 * index, 3.14159),  # local +x faces into the room
                0.9,
                1.0,
                vending.height,
                names=dict(vending.names),
                color_rgb=choice.rgb,
                semantics={"color": choice.key},
                is_landmark=True,
            )
        )

    interior = box(0.2, 0.2, width - 0.2, depth - 0.2)
    goals = [goal_in_front(e, robot_radius) for e in entities if e.is_landmark]
    spawn = random_free_pose(interior, entities, rng_spawn, robot_radius)  # before clutter
    entities += place_clutter(  # required: a test asserts it
        entities,
        interior,
        rng_clutter,
        robot_radius,
        specs=[("trash_bin", 0.5, 0.5, 0.9)],
        count=cfg["n_clutter"],
        host_categories=("wall",),
        avoid=[spawn[:2], *(g.pose[:2] for g in goals)],
    )
    regions = [
        Region(
            id="east_wall",
            polygon=((9.0, 0.2), (11.8, 0.2), (11.8, 7.8), (9.0, 7.8)),
            names={"en": "east wall", "ja": "東の壁"},
        )
    ]
    return World(
        schema_version=1,
        world_id="",
        recipe="room",
        seed=seed,
        config=dict(cfg),
        bounds=(0.0, 0.0, width, depth),
        entities=entities,
        navigable=navigable_from_entities(interior, entities),
        regions=regions,
        spawn=spawn,
        goals=goals,
        robot_radius=robot_radius,
    )
```

登録して生成すると seed 0 は *"Head to the white vending machine."* という指示になります。色によって参照が一意になり、生成・決定性・A* オラクルのテストを変更なしで通過します。

## チェックリスト {#checklist}

3 段階あります。最初だけで生成・検証・走行・テストができます。2 段階目で見た目が名前らしくなり、3 段階目は編集不要な箇所を探し回らないための一覧です。

### 必須 {#required}

| 場所 | 内容 | 省略すると |
|---|---|---|
| `gen/recipes/<name>.py` | `DEFAULTS`、`@register`、`build`、障害物を含むモジュール | — |
| `gen/recipes/__init__.py` | 末尾の import リストに追加 | `KeyError: unknown recipe`。テストからも見えない |
| `assets/catalog/landmarks.yaml` | 新カテゴリの `height`、`names`（en/ja）、ゴールなら `landmark: true`、任意の `color_rgb` / `color_choices` / `texture` | `catalog.spec` が `KeyError`。カテゴリの `color_choices` にない `semantics["color"]` は**黙って失敗**し、*"Head to the None vending machine."* が曖昧さなしとして受理される |
| `pyproject.toml` → `[tool.mypy] files` | モジュールパスを追加 | **何も起きない**。指定ファイルだけで mypy が成功し、新モジュールは未検査 |
| `render/textures.py` → `FLOOR_BY_RECIPE` | 床用 `(kind, colour)` 行 | 灰色の市松模様。外殻コントラストもこの床で検査するため、どちらかの外殻と輝度差 0.30 以上になる値を選ぶ |
| `tests/test_robot.py`、`test_architecture.py`、`test_lighting.py`、`test_dressing.py` | 各先頭の `RECIPES` タプルへ追加 | ロボット、天井、照明リグ、装飾の不変条件が未検査 |
| `tests/test_signs.py`、`test_materials.py`、`test_mesh_assets.py` | 固定 5 レシピのリストへ追加。最初の 2 ファイルは各 2 つの `parametrize`、最後は 2 つの `parametrize` とインラインの `for recipe in (…)` | 同様に成功したテストの保証が弱くなる。部分集合の `HINT_RECIPES`、`FIXTURE_RECIPES`、`CLAD`、`test_architecture` / `test_lighting` / `test_sky` の屋内のみリスト、`test_materials` の `floor/<recipe>` 写真スロット 3 レシピは意図的。対象の性質がある場合だけ追加 |
| `docs/` ページ、`README.md` | [アーキテクチャ](../architecture.md)、モジュール一覧、クイックスタートのコメント、`--recipe` 行、README のレシピ列挙と件数 | 古い文書 |
| `pixi run gen-maps`、`docs/img/floormaps.png` | `gen-maps` は `out/floormaps/<recipe>_tiles.png` にタイルを出力。`docs/img/` の合成図は手作業（生成コードなし）なので図と代替テキストを再作成 | フロアマップ図に新レシピが出ない |

### 任意の描画層 {#recipe-optional}

すべて最終列のフォールバックがあり、`Entity` に影響しません。設定の有無でシリアライズしたワールドとグリッドはバイト単位で同一です。

| 場所 | 得られるもの | フォールバック |
|---|---|---|
| `render/lighting.py` → `_INDOOR_PROFILES` | 補助光の強さ、設備光の色と強度、環境色、ビューアー環境マップによる室内の雰囲気 | 暖色の店舗用行 |
| `render/lighting.py` → `_SUN_AIM` | ドアから斜めに入る主光の高度・方位 | `config["outdoor"]` で選ぶ屋内・屋外既定値 |
| `render/lighting.py` → `_FIXTURE_LAYOUT` | 4 つの天井照明位置（restaurant では 1 つを厨房上へ移動） | bounds 上の正方格子 |
| `assets/textures/manifest.yaml` → `floor/<recipe>` | 手続き型の代わりの写真床 | `FLOOR_BY_RECIPE` |
| `assets/textures/manifest.yaml` → `<category>/<recipe>` | 共通カテゴリ材質のレシピ別調整（同梱例は `store/hospital`） | カテゴリ単独スロット |
| `render/fixtures.py` → `FIXTURE_BUILDERS`、`render/dressing.py` → `RULES`、`render/materials.py` → `FINISH_BY_CATEGORY` | 設備形状、棚上の商品、表面仕上げ。レシピではなく**カテゴリ**をキーにするので、既存カテゴリは変更不要、新カテゴリは 3 つとも必要 | カタログ色・テクスチャの押し出し角柱 |
| `render/signs.py` | `(category, names, semantics)` から看板を解決。カウンターは `semantics["service"]` で有効化 | 看板なし |
| `render/facade.py` | `store` / `building` エンティティ用の店構え | 角柱 |
| `gen/recipes/palettes.py`、`genres.py` | 店舗・建物・キオスクを配置する場合のジャンル語彙と看板帯の色 | — |
| `World.nav_graph_hint` | スケルトンに代わる信頼できるグラフと、レシピの位相構造の検査場所（restaurant は 25 サイクルを固定）。全構造位置が設定の純粋関数である必要がある。`tests/test_navgraph.py` がシード間のバイト同一性と全ノードの自由空間内配置を検査するので `HINT_RECIPES` に追加 | 膨張自由空間のスケルトン。mall と plaza はこの経路を検証し続けるため意図的に hint なし |

### 自動追従：編集不要 {#auto-adapting-no-edit}

- `tests/test_recipes.py`、`test_determinism.py`、`test_oracle.py` は `available_recipes()` でパラメーター化します。20 シードでの生成不変条件、シード間の多様性、追加のみの障害物、同シード同一性、グローバル RNG 汚染への耐性、描画品質に影響されないワールドとグリッド、A* オラクルの成功率 95% 以上が登録直後から適用されます。
- `pixi run gen-maps`、`oracle-eval`、`omnivla-eval` の既定は `available_recipes()`。全 `--recipe` フラグは自由文字列で、`pixi.toml` にレシピ名はありません。
- 環境、ROS ブリッジ、ビューアー、レンダラーは `world.config` と `world.recipe` を読みます。上記の表以外にレシピ名を列挙する箇所はありません。

## 検証 {#verifying-it}

```bash
# does it register, generate and describe itself?
pixi run python -c "from waymark_sim.gen.generate import generate_world as g; w = g('<name>', 0); print(w.world_id, w.instruction.texts)"

# the suites that pick the recipe up automatically (the oracle one takes a minute)
pixi run test tests/test_recipes.py tests/test_determinism.py tests/test_oracle.py -k <name>

# a look at it
pixi run render-preview -- --recipe <name>
pixi run sim -- --recipe <name> --autopilot

# then the whole gate
pixi run check-hooks
```

!!! warning
    三人称カメラはロボット後方 `third_back = 2.2` m にあります。背後の壁からそれ未満の位置に spawn するとカメラが部屋外に出て、ログに問題がなくても `third_rgb` は壁の裏の平坦な灰色画像になります。`random_free_pose` は全自由空間から位置と向きを抽選するため、一部シードで発生します。これは初期位置の多様性との許容済みのトレードオフで、壁から移動すれば解消します。`front_rgb`、LiDAR、指標には影響しません。
