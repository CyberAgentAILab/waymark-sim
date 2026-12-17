<!-- translation-source: e9a353bf8687a52c51e3c36babfc1afdf3072e03 -->
<!-- translation-source-sha256: 2cccbfede238061f914338ee3494a95dc6143fee28df178346bf4e152b62c6f0 -->
# 設定リファレンス {#configuration-reference}

変更したい内容に合わせて設定場所を選びます。レシピの `config` はワールドを、
`WaymarkEnv` に渡す設定データクラスは実行・観測の方法を定めます。
CLI のフラグで選べるのは、各コマンドが公開する一部の設定です。

## 設定する場所 {#where-to-configure}

| 変更する内容 | 設定場所 | 詳細 |
|---|---|---|
| レイアウト、物体数、生成時のクリアランス | レシピの `config` 辞書 | [レシピ設定](#recipe-settings) |
| 時間刻み、速度制限、エピソード長 | `sim_config=SimConfig(...)` | [シミュレーション](#simulation) |
| 観測辞書に含めるキー | `obs_config=ObsConfig(...)` | [観測](#observations) |
| 走査角、ビーム数、測距範囲 | `lidar_config=LidarConfig(...)` | [LiDAR](#lidar) |
| カメラの位置・解像度・描画品質 | `render_config=RenderConfig(...)` | [描画](#rendering) |
| シード、ビューア、ポリシー、実行上限 | コマンドごとのフラグ | [CLI での指定](#cli-overrides) |
| 編集する固定レイアウト | ワールドドキュメントの YAML | [ワールドドキュメントの範囲](#world-document-boundary) |

[Env API のコンストラクター](env-api.md#constructor)では、
`floor_map_resolution=0.05`（フロアマップの1画素あたりのメートル）、
`lang=None`（ワールドの言語を使う）、`world_cache_size=16`（生成ワールドの
キャッシュ数。`0` で環境側のキャッシュを無効化）も指定できます。
`floor_map_resolution` は、占有・経路計画グリッドの解像度を定めるレシピの
`map_resolution` とは独立しています。

## Python で上書きする {#python-overrides}

次の例は床上の小物を無効化し、制御周期を0.1秒にして、LiDAR と指示だけを
観測として選び、LiDAR の測距範囲を上書きします。default の pixi 環境で実行できます。
GL や任意アセットは不要です。

```python
from waymark_sim.config import LidarConfig, ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv

simulation = SimConfig(frame_skip=2, max_episode_steps=10)
observations = ObsConfig(pose=False, goal_local=False, instruction=True)
env = WaymarkEnv(
    recipe="supermarket",
    config={"n_clutter": 0},
    sim_config=simulation,
    obs_config=observations,
    lidar_config=LidarConfig(num_beams=180, range_max=8.0),
)
try:
    observation, info = env.reset(seed=0)
    assert set(observation) == {"lidar", "instruction"}
    assert observation["lidar"].shape == (180,)
    assert simulation.control_dt == 0.1
    assert env.get_world().config["n_clutter"] == 0
finally:
    env.close()
```

設定データクラスは frozen なので、環境の構築時に新しいインスタンスを渡します。
これらは Python の引数であり、レシピの `config` 内に入れるキーではありません。
観測キーの選択では `info` の特権情報は削除されません。画像や言語を使うポリシーを
接続する前に、[観測と特権情報](concepts.md#the-control-loop)を確認してください。

## レシピ設定 {#recipe-settings}

`generate_world(recipe, seed, config)` と `WaymarkEnv(recipe=..., config=...)` は、
指定した辞書でレシピの既定値を上書きします。未指定のキーは既定値を使う浅いマージです。
シードは生成関数または `reset` の別引数であり、レシピ設定のキーではありません。
[再現](concepts.md#seeds-and-repeatable-comparisons)にはコード・設定・シード・アセットの条件を固定します。

以下は共通設定とよく使う入口です。レシピ固有の追加キーは、下で案内する各モジュールの
`DEFAULTS` にあります。

| キー | 型 / 単位 | 既定値 | 効果と有効条件 |
|---|---|---|---|
| `width`, `depth` | `float`, m | supermarket `30 × 20`、mall `60 × 40`、plaza `80 × 60`、hospital `40 × 25`、restaurant `26 × 21` | ワールドの範囲。変更後もレシピのレイアウト制約を満たす必要があります。 |
| `robot_radius` | `float`, m | 5レシピとも `0.30` | ゴール生成とレイアウト検証で使うロボットのクリアランス。 |
| `map_resolution` | `float`, m/cell | `0.05`、plaza は `0.1` | 検証・ナビゲーション・経路計画用の占有グリッド。フロアマップ画像の解像度ではありません。 |
| `n_clutter` | `int`, 個数 | supermarket `5`、mall `8`、plaza `10`、hospital `6`、restaurant `6` | 床上の小物の要求数。`0` で無効化します。配置できる数が少なくなる場合があります。描画品質によらず実体のある形状です。 |
| `lang` | `str` | `"en"` | 生成指示の主言語（`"en"` または `"ja"`）。`WaymarkEnv(lang=...)` は別途エピソードの表示言語を選びます。 |
| `lidar_range_max` | `float`, m | plaza は `30.0`、他は未指定（環境のフォールバック値 `12.0`） | `lidar_config` を明示的に渡さない場合に使います。 |
| `outdoor` | `bool` | plaza は `True`、他は未指定（照明のフォールバック値 `False`） | 屋外の照明プロファイルを選びます。壁が通行可能になるわけではありません。 |
| `instruction_target` | `str`, entity id | 未指定（シードによる選択） | 到達可能なランドマークを指示の対象として固定します。他の対象へのフォールバックはありません。[対象の指定](world-document.md#top-level-keys)を参照してください。 |

レシピ固有の設定は、既定値とビルダーの制約を併せて確認してください。
辞書全体に対する検証スキーマはありません。任意のキーが一律に拒否されるわけではなく、
成立しないレイアウトでは生成が失敗する場合があります。

| レシピ | 追加設定の例 | 既定値と制約 |
|---|---|---|
| supermarket | `n_shelf_rows`, `shelf_depth`, `min_aisle_width`, `n_checkouts` | [supermarket.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/supermarket.py) |
| mall | `store_depth`, `n_north_stores`, `n_furniture` | [mall.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/mall.py) |
| plaza | `n_trees`, `n_benches` | [plaza.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/plaza.py) |
| hospital | `corridor_width`, `n_north_rooms`, `n_sw_rooms`, `n_se_rooms` | [hospital.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/hospital.py) |
| restaurant | `n_table_cols`, `boh_depth`, `kitchen_width`、通路幅の下限 | [restaurant.py](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/gen/recipes/restaurant.py)。`n_table_rows` は座席数を定める3行の計画に一致させる必要があります。 |

## シミュレーション {#simulation}

`waymark_sim.config` から `SimConfig` をインポートし、`sim_config` に渡します。
以下はコンストラクターの既定値であり、ランナーが独自の設定を適用する前の値です。

| フィールド | 型 | 既定値 | 単位 / 効果 |
|---|---|---|---|
| `dt` | `float` | `0.05` | 物理サブステップの秒数。正の値を使います。 |
| `frame_skip` | `int` | `4` | 1アクションあたりのサブステップ数。正の個数を使います。`control_dt = dt * frame_skip`、通常は `0.2 s` です。 |
| `robot_radius` | `float` or `None` | `None` | 衝突半径（m）。`None` は `World.robot_radius` を使います。上書きしてもワールドのゴールは再生成されません。 |
| `max_lin_vel` | `float` | `1.0` | 並進アクションの上限、m/s。 |
| `max_ang_vel` | `float` | `2.0` | 角速度アクションの上限、rad/s。 |
| `max_episode_steps` | `int` | `1000` | 打ち切りまでの `step` 呼び出し回数。 |

共通の `make_env` ランナーは、明示的な上書きがなければ OmniVLA に `max_lin_vel=0.5`、
他のポリシーに `1.0` を使います。ランナーの既定値はデータクラス単体の既定値と
同じとは限りません。[ポリシーの設定](policies.md)も参照してください。

## 観測 {#observations}

`waymark_sim.config` から `ObsConfig` をインポートし、`obs_config` に渡します。
全フィールドが `bool` で、`True` にしたキーを観測辞書に含めます。
形状と意味は[観測スキーマ](env-api.md#observation-schema)に定義されています。

| フィールド | 既定値 | 条件 |
|---|---|---|
| `lidar` | `True` | `LidarConfig` を使います。 |
| `pose` | `True` | ワールド座標での真の姿勢。 |
| `goal_local` | `True` | ロボット座標での真のゴール。 |
| `front_rgb` | `False` | レンダラーが必要です。 |
| `goal_rgb` | `False` | レンダラーが必要です。ゴール姿勢での画像です。 |
| `third_rgb` | `False` | レンダラーが必要です。 |
| `topdown_rgb` | `False` | レンダラーが必要です。 |
| `floor_map_rgb` | `False` | 固定のフロアマップ画像。GL レンダラーは不要です。 |
| `floor_map_semantic` | `False` | 固定のカテゴリ別ラスター。GL レンダラーは不要です。 |
| `instruction` | `False` | 生成された指示。日本語の値も取得できますが、宣言されたテキスト空間が受理するのは表示可能な ASCII だけです。 |
| `collision` | `False` | 現在のステップの衝突インジケーター。 |

カメラのキーには `render_config=RenderConfig(...)` が必要です。なしで要求すると
`ValueError` になります。画面なしのプロセスでも描画には動作する GL バックエンドが必要です。
`RenderConfig` だけではカメラの観測キーは有効になりません。
共通ランナーはポリシーに合わせて観測キーを選ぶため、上記の単体の既定値を
そのまま使うわけではありません。

## LiDAR {#lidar}

`waymark_sim.config` から `LidarConfig` をインポートし、`lidar_config` に渡します。
明示的なインスタンスはワールドの `lidar_range_max` より優先されます。

| フィールド | 型 | 既定値 | 単位 / 効果 |
|---|---|---|---|
| `num_beams` | `int` | `360` | ビーム数。2 未満は `ValueError` になります。 |
| `angle_min` | `float` | `-π` | 最初のビームの角度、rad。 |
| `angle_max` | `float` or `None` | `None` | 最後のビームの角度、rad。`None` は全周走査を計算し、最後は `angle_min + 2π` の1増分手前にします。 |
| `range_min` | `float` | `0.05` | 返す距離の下限、m。 |
| `range_max` | `float` | `12.0` | 返す距離の上限、m。ヒットがない場合もこの値です。`range_min` より大きくします。 |
| `frame_id` | `str` | `"laser"` | `to_laserscan_meta()` が出力するフレーム id。 |

`None` の解決後は `angle_increment = (angle_max - angle_min) / (num_beams - 1)` で、
`0 <= i < num_beams` に対して角度は `angle_min + i * angle_increment` です。
クラスがすべての数値の組み合わせを検証するわけではありません。

## 描画 {#rendering}

`waymark_sim.render.config` から `RenderConfig` をインポートし、`render_config` に渡します。
これらは描画に影響し、衝突やシリアライズされたワールドには影響しません。
描画レイヤーとコストは[品質プリセットの表](rendering.md#quality-presets)で説明し、
以下では設定可能なフィールドを示します。

| フィールド | 型 | 既定値 | 単位 / 効果 |
|---|---|---|---|
| `width`, `height` | `int` | `320`, `240` | 出力画素数。正の寸法を使います。 |
| `front_fov_x_deg` | `float` | `100.0` | 前方透視カメラの水平視野角、度。 |
| `front_model` | `str` | `"pinhole"` | `"pinhole"` または `"fisheye"`。fisheye は広角の透視画像を後処理します。 |
| `camera_height` | `float` | `0.40` | 前方カメラの高さ、m。 |
| `camera_forward` | `float` | `0.10` | 前方カメラの前方オフセット、m。 |
| `third_back` | `float` | `2.2` | 三人称カメラの後方オフセット、m。 |
| `third_up` | `float` | `1.6` | 三人称カメラの高さ、m。 |
| `third_pitch` | `float` | `0.35` | カメラの下向きのピッチ、rad。 |
| `topdown_margin` | `float` | `1.0` | 俯瞰表示の各辺に加える余白、m。縦横比を合わせるためさらに広がる場合があります。 |
| `quality` | `str` | `"high"` | `"fast"` または `"high"`。 |
| `ambient` | `float` or `None` | `None` | 環境光を上書きするスカラー値。`None` はレシピの照明リグを使います。 |
| `sun_intensity` | `float` or `None` | `None` | 影を作る主光源の強度の上書き。`None` は照明リグを使います。 |

設定の構築だけでは GL を開かないため、次の小さな例もディスプレイなしで実行できます。

```python
from waymark_sim.render.config import RenderConfig

rendering = RenderConfig(width=160, height=120, quality="fast")
assert rendering.front_camera().width == 160
assert rendering.effective_supersample() == 1
```

このインスタンスを `render_config=rendering` に渡し、カメラ観測は別途選びます。
描画前に[プラットフォームの要件](getting-started.md#quirks)を確認してください。

## CLI での指定 {#cli-overrides}

フラグはコマンドごとに定義されており、Python の全設定を指定する汎用の CLI
`--config` フラグはありません。`pixi run sim` の正本は[対話操作の引数表](interactive-play.md#run_simpy-arguments)です。
引数は `--` の後に渡します。

```bash
pixi run sim -- --recipe supermarket --seed 0 --policy astar --headless --no-camera --max-steps 3 --speed 100
```

ビューアもカメラ描画も使わず、ループの3ステップ後に終了します。
`--max-steps` は CLI のループ上限であり、`SimConfig.max_episode_steps` を設定しません。
`--speed` は実時間での待ち時間を変え、シミュレーションの制御周期は変えません。
`--headless` はブラウザービューアを無効にしますが、カメラは無効になりません。
カメラは `--no-camera` で無効にします。対応フラグは `pixi run sim -- --help` または
各コマンドの help で確認してください。`gen-world` はレシピ・シード・言語・出力先を
指定できますが、任意のレシピ設定の上書きは公開していません。

## ワールドドキュメントの範囲 {#world-document-boundary}

ワールドドキュメントは1つの固定レイアウトを保持します。
`WaymarkEnv` のコンストラクター引数全体をシリアライズするものではありません。
利用可能なキーと検証は[ワールドドキュメント形式](world-document.md#top-level-keys)に従います。

形状・spawn・`robot_radius` と、任意の `map_resolution`、`lang`、`outdoor`、
`lidar_range_max`、`instruction_target` を保持します。`SimConfig`、`ObsConfig`、
`LidarConfig`、`RenderConfig`、シードは含みません。これらの実行時の設定は別に渡します。
`n_shelf_rows` などのレシピ引数で固定レイアウトを再生成することはできません。
完全なワールドダンプの用途の違いは[ドキュメントと完全ダンプ](world-document.md#document-or-full-dump)を参照してください。
