<!-- translation-source: 4fc3efdc9dc6d4bf7d662e7925a90333bc5bc974 -->
<!-- translation-source-sha256: 1435f9ac116d864b389497a42ead26b46c938e2efde1758c9a283fb19b6f749e -->
# Env API リファレンス {#env-api-reference}

`WaymarkEnv` は、エピソードのリセット・観測の取得・行動の適用を行う Gymnasium 環境です。
まず下の目的別索引を参照してください。実行可能な例の後に詳細リファレンスが続きます。

## 目的から API を探す {#find-an-api-by-task}

| 目的 | API の入口 | 例・詳細 |
|---|---|---|
| ワールドを生成・再読込する | `generate_world`、`save_world`、`load_world` と `WaymarkEnv` の `world=` | [固定ワールドの例](#generate-or-load-a-fixed-world)、[編集可能なワールドドキュメント](world-document.md#world-document) |
| エピソードを開始・再開する | `env.reset(seed=...)` → `(obs, info)` | [最小ループ](#minimal-episode-loop)、[リセットとコンストラクター](#environment-reference) |
| シミュレーションを進める | `env.step(action)` → `(obs, reward, terminated, truncated, info)` | [最小ループ](#minimal-episode-loop)、[行動の形式と単位](#actions) |
| ポリシーの観測を選ぶ | `obs_config=` に渡す `ObsConfig` | [最小ループ](#minimal-episode-loop)、[観測スキーマ](#observation-schema)、[設定](configuration.md#observations) |
| カメラ画像を取得する | `env.camera_frame(...)` と `ObsConfig` で選ぶカメラキー | [カメラの例](#read-a-camera-frame)、[レンダリング](rendering.md) |
| 描画リソースを解放する | `finally` 内の `env.close()` | [最小ループ](#minimal-episode-loop) |
| ポリシーを接続する | `policy.reset(obs, info)` の後、`policy(obs, info)` から次の行動を得る | [ポリシー契約](policies.md#policies) |

アプリケーションからは、このページに記載するインポートとメソッドを入口として使ってください。
[アーキテクチャ](architecture.md)と[レシピ開発ガイド](development/adding-a-recipe.md)は、
内部の生成・幾何・描画モジュールを説明します。インポートできる内部ヘルパーや、環境の
アンダースコアで始まる属性が、そのままアプリケーション向けの追加 API になるわけではありません。
`info` には真値の姿勢やリセット時のナビゲーショングラフなど、特権的な診断情報が含まれます。
ポリシーには実験で許可した入力だけを渡してください。`obs` のキーを選んでも、`info` の特権情報は除去されません。

## 最小のエピソードループ {#minimal-episode-loop}

この独立した例は pixi の `default` 環境の Python で実行でき、カメラや GL コンテキストは不要です。
LiDAR と英語の指示を選択し、速度ゼロの行動を入力して、設定した3ステップの上限で停止します。
ポリシーを接続する際は行動をポリシーの出力に置き換え、`terminated` または `truncated` の
どちらかが真になったら、次のエピソードを始める前にループを終了します。

```python
from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv

env = WaymarkEnv(
    recipe="supermarket",
    sim_config=SimConfig(max_episode_steps=3),
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
    lang="en",
)
try:
    obs, info = env.reset(seed=0)
    assert set(obs) == {"lidar", "instruction"}
    print(obs["instruction"])
    terminated = truncated = False
    while not (terminated or truncated):
        obs, reward, terminated, truncated, info = env.step([0.0, 0.0])
    assert truncated
finally:
    env.close()
```

`reset(seed=0)` は、コードと設定が同じ条件で生成を固定し、エピソードを最初から再開します。
[再現条件](concepts.md#seeds-and-repeatable-comparisons)も参照してください。`reward` は成功時に1、それ以外で0です。
速度ゼロの行動は API の使用例であり、ナビゲーション用のポリシーではありません。
`finally` により、後からカメラを有効にした場合や例外が発生した場合も描画リソースを解放します。

## 固定ワールドを生成・読み込む {#generate-or-load-a-fixed-world}

レシピ設定の `lang` は指示の主言語を指定します。同梱テンプレートで指定できるのは
`en` と `ja` です。未対応の値には `GenerationError` が返ります。

`generate_world` は `World` を返します。シリアライズ用ヘルパーは完全な YAML スナップショットを
保存・読み込みします。この例は一時ファイルを使い、終了後に削除します。
`WaymarkEnv(world=...)` にそのワールドを渡すとレイアウトが固定され、リセットのシードを変えても別のレイアウトを生成しません。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from waymark_sim.core.serialization import load_world, save_world
from waymark_sim.env import WaymarkEnv
from waymark_sim.gen.generate import generate_world

world = generate_world("supermarket", seed=0)
with TemporaryDirectory() as directory:
    path = Path(directory) / "world.yaml"
    save_world(world, path)
    restored_world = load_world(path)
    env = WaymarkEnv(world=restored_world)
    try:
        obs, info = env.reset(seed=0)
        assert info["world_id"] == world.world_id
    finally:
        env.close()
```

既存の完全スナップショットでは `load_world(Path("path/to/world.yaml"))` を呼び出し、同様に返された
ワールドを渡してください。[ワールドドキュメント](world-document.md#world-document)は編集用の別形式です。
`load_world` ではなく、リンク先の例に従って `generate_from_document` で読み込みます。

## カメラフレームを取得する {#read-a-camera-frame}

この例には `default` 環境と、動作する [OpenGL](getting-started.md#quirks) が必要です。
観測に毎回カメラキーを加えることなく、必要なときだけ `(height, width, 3)` の RGB `uint8` 配列を描画します。
代わりに、リセットと各ステップで `obs["front_rgb"]` を受け取るには、`ObsConfig(front_rgb=True, ...)` を
有効にして `RenderConfig` を渡します。残りの観測フラグは、それぞれの設定値を保ちます。

<!-- not executed: requires a working OpenGL context; run separately from camera-free examples -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv
from waymark_sim.render.config import RenderConfig

env = WaymarkEnv(
    obs_config=ObsConfig(pose=False, goal_local=False),
    render_config=RenderConfig(width=160, height=120, quality="fast"),
)
try:
    obs, info = env.reset(seed=0)
    frame = env.camera_frame("front_rgb", supersample=1, shadows=False)
    assert frame.shape == (120, 160, 3)
    assert frame.dtype.name == "uint8"
    assert "front_rgb" not in obs
finally:
    env.close()
```

## 環境の詳細リファレンス {#environment-reference}

### コンストラクター {#constructor}

<!-- not executed: constructor overview; defaults are instantiated internally -->
<!-- pytest.mark.skip -->
```python
WaymarkEnv(
    recipe="supermarket", config=None, world=None,
    sim_config=None, obs_config=None, lidar_config=None,
    render_config=None,            # RenderConfig() enables camera keys
    floor_map_resolution=0.05, lang=None,
    world_cache_size=16,            # per-instance cache of world_id -> derived data
)
```

レシピの既定値を上書きするには `config=…`、固定した独自のワールドを使うには `world=…` を渡します。どちらも指定しなければシードに基づいて生成します。`sim_config=None` と `obs_config=None` は、内部で `SimConfig()` と `ObsConfig()` を生成します。`render_config` なしでカメラのキーを要求すると、その場で例外が発生します。

`reset(seed=…)` で同じシードを再利用すると、2段階のキャッシュが働きます。
`generate_world` はレシピ・シード・設定ごとのレイアウトを、各環境は `world_id` ごとの
衝突インデックス・占有グリッド・グラフ・フロアマップを保持します。生成ワールドは独立した
深いコピーとして返し、メッシュの選択は毎回最新のマニフェストを読みます。
`world=` や `options={"world": …}` の独自ワールドは、編集しても元の `world_id` が
残りうるため、常に再構築します。
シードに基づいて生成する環境では、次のリセットでワールドを指定しなければ、
切り替え前と同じシードでも、そのシードに対応する生成ワールドに戻ります。

シードを再利用しない場合、どちらも効果はありません。`world_cache_size` はシードのプールに
合わせて設定してください（`0` で環境側のキャッシュを無効化）。導出したグリッドや画像には
ワールドごとに数 MB 必要です。

### メソッドとプロパティ {#methods-properties}

| メンバー | 説明 |
|---|---|
| `reset(*, seed, options)` | シードに基づいて生成します。シードを指定したリセットでは同一のエピソードを再開します。`options={"world": …}` で独自のワールドに切り替えます。 |
| `step(action)` | gym の5要素タプルを返します。`terminated` は `goal.radius` 内への到達、`truncated` は `max_episode_steps` への到達を表します。 |
| `close()` | 描画リソースを解放します。例外発生時も呼べるよう `finally` を使ってください。 |
| `apply_command(cmd)` | 下記の対話コマンド。ビューアーや ROS のゴールがエピソードを変更するための入口です。 |
| `get_nav_graph()` | 現在のエピソードの `networkx` ナビゲーショングラフ。リセット後は `info["nav_graph"]` からも取得できます。ワールドの初期化時にグラフと各辺の経路座標の配列をコピーするため、どちらを編集してもキャッシュ内のグラフは変わりません。 |
| `camera_frame(key, *, supersample, shadows)` | 観測辞書の外で、必要時にカメラを描画します。画像を使わない方策に接続したビューアー向けで、誰も使わないフレームの描画コストをステップごとに払わずに済みます。`supersample=1, shadows=False` は軽量プレビュー、`None` は品質プリセットに従います。`render_config` が必要です。 |
| `get_world()` / `get_occupancy_grid()` | 現在の `World` とその `OccupancyGrid`。 |
| `true_pose` · `goal` · `robot_radius` · `active_path` | 真値の姿勢、現在の `GoalSpec`、ロボット半径、内蔵追従器が追跡中の経路（可視化用）。 |

### 対話コマンド — `apply_command(cmd)` {#interactive-commands-apply_commandcmd}

| `cmd["type"]` | ペイロード | 効果 |
|---|---|---|
| `set_goal` | `pose: [x, y, yaw?]` | 新しい `GoalSpec`（半径 0.5）。yaw は省略可能です。 |
| `teleport` | `pose: [x, y, yaw]` | ロボットを移動します。 |
| `set_instruction` | `text: str` | 生成された指示をエピソード終了まで上書きします。空文字列で元に戻します。 |

## 設定データクラス {#configuration-dataclasses}

[設定リファレンス](configuration.md)に `SimConfig`、`ObsConfig`、`LidarConfig`、
`RenderConfig` の型・既定値・単位・条件と、[Python での上書き例](configuration.md#python-overrides)をまとめています。
カメラのキーやポリシーに許可する入力を選ぶ前に、[観測の選択](configuration.md#observations)を確認してください。

## 観測スキーマ {#observation-schema}

名前と形式は固定で、`ObsConfig` で使用する項目を選びます。カメラのキーには `RenderConfig` が必要です。
フロアマップはレイアウトの初期化時に生成します。有効にした RGB とセマンティックのマップ配列は
観測ごとにコピーを返すため、配列を直接編集してもキャッシュには影響しません。

| キー | 形状 / 型 | 意味 |
|---|---|---|
| `lidar` | `(N,) f32` | 距離 [m] |
| `pose` | `(3,) f32` | ワールド座標系の `x, y, yaw` |
| `goal_local` | `(3,) f32` | ロボット座標系の `x_forward, y_left, Δyaw` — **姿勢**によるゴール指定 |
| `front_rgb` | `(H,W,3) u8` | 一人称カメラ（広角 / 魚眼を設定可能） |
| `goal_rgb` | `(H,W,3) u8` | ゴールで描画した画像 — **画像**によるゴール指定 |
| `third_rgb` / `topdown_rgb` | `(H,W,3) u8` | 三人称 / 俯瞰カメラ。**ロボットが写る**のはこの2種類だけです。自視点カメラは外装の内側にあるため、`front_rgb` / `goal_rgb` ではロボットを非表示にします（[フォトリアリズム](rendering.md#photorealism)を参照）。 |
| `floor_map_rgb` | `(Hm,Wm,3) u8` | 人が見るためのフロアマップ |
| `floor_map_semantic` | `(C,Hm,Wm) u8` | カテゴリ別のセマンティックラスタ |
| `instruction` | `str` | 言語によるゴール（**言語**モダリティ） |
| `collision` | `{0,1}` | このステップで衝突が発生したか |

## アクション {#actions}

<!-- not executed: action fragments require v, omega, wp and numpy -->
<!-- pytest.mark.skip -->
```python
# cmd_vel mode (default) — clamped to max_lin_vel / max_ang_vel
action = np.array([v, omega], dtype=np.float32)

# waypoints mode — relative path tracked by the built-in pure pursuit
action = {"mode": "waypoints",
          "waypoints": wp}          # (K, 3) robot frame [x_forward, y_left, yaw]
```

ウェイポイントモードは、*方策の品質*と*追従の品質*を切り分けます。OmniVLA がウェイポイントのまとまりを出力し、環境の追従器がそれを追跡します。

## Info 辞書 {#info-dict}

**すべてのステップ**に `world_id`、`episode_id`、`instruction`、`instruction_overridden`（bool）、`collision`（bool）、`collision_count`、`true_pose`、`success`、`distance_to_goal`、`shortest_path_length`（SPL の基準）が含まれます。**リセット時にはさらに**、エピソードごとに固定のデータとして `instruction_texts`（en/ja）、`floor_map_meta`（`origin`、`resolution`、`height_px` — ワールド座標↔画素）、`nav_graph`（networkx）、`nav_graph_json` が含まれます。

手入力の指示が有効な間、文面が自動生成された指示と同じ場合も `instruction_overridden` は真になります。
`set_instruction` コマンドの後は、次のステップを待たずに `env.instruction_info()` で現在の文面とフラグを取得できます。

## ワールドのカスタマイズ {#customizing-worlds}

1. **レシピ設定の上書き:** `WaymarkEnv(recipe="mall", config={...})`。
2. **Python で World を編集:** 生成後、使用前にエンティティを追加・削除します。
3. **YAML の往復変換:** `core.serialization` でシリアライズし、手で編集して読み込み、`world=…` で渡します。往復変換は厳密です（テスト済みの不変条件）。
4. **ワールドドキュメント:** カタログに対する差分で記述する、シードを含まない YAML レイアウトを作成またはエクスポートし、`generate_from_document` で `generate_world` の検証ゲートを通して読み込みます。形式と3の完全ダンプとの違いは[ワールドドキュメント形式](world-document.md#world-document)を参照してください。

### ブラウザーでワールドドキュメントを編集する {#world-editor}

YAML のワールドドキュメント（[形式](world-document.md#world-document)、`pixi run world-document` でエクスポート）は、手書きの代わりに viser エディターで編集できます。

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-editor -- out/world_document/world_document.yaml
```

[![実際の restaurant エディター: 1 保存と履歴、2 追加・開始位置、3 エンティティ選択、4 座標と回転、5 レイアウトのプレビュー](../img/editor-guide.svg)](../img/editor-guide.svg)

seed 0 で出力した restaurant 文書をソフトウェア WebGL で表示。箱はフットプリントの近似で、この画面では未選択です。 画像を選ぶと原寸で確認できます。

| 番号 | 操作 |
|---|---|
| 1 · Document | **save**、**undo**、**redo**、**grid snap**。保存前に上部の指示・エラーを確認。 |
| 2 · Place on the floor | カテゴリを選び、次の床クリックで追加。**spawn** で開始位置を移動。 |
| 3 · Selected entity | 箱または **entity** で選択し、各フィールドを編集。 |
| 4 · Transform | 座標入力や **rotate 90°**。下にサイズ・高さ・属性が続く。 |
| 5 · Layout | 俯瞰レイアウトを確認。輪郭の領域は編集不可。 |

<http://localhost:8080> を開きます。俯瞰ビューでは、各エンティティがカタログの色の箱で表示されます（多角形フットプリントはバウンディングボックスによる近似）。領域は輪郭のみで、編集できません。箱をクリックするか **entity** ドロップダウンで選択し、xy ギズモのドラッグや座標入力で移動、90°回転、サイズと高さの変更、`id` と en/ja 名、ランドマークの指定、カテゴリの色、フラグの編集、複製、削除ができます。多角形のサイズ変更では、既存の原点を中心にローカル頂点を拡縮します。高さだけを変更した場合、フットプリントは維持します。頂点を編集する UI はありません。ギズモの画面上の大きさは一定で、ドロップ時には **grid snap** に吸着します。

**Add** は、次に床をクリックした場所に、選択したカテゴリの新しいエンティティを配置します。サイズはドキュメント内でそのカテゴリの最初のエンティティと同じです（多角形ではローカルの幅・奥行きの範囲を使用）。**spawn** は、次に床をクリックした場所へ開始位置を移します。**Undo** と **redo** はドキュメントのスナップショットのスタックをたどります。

編集結果は即座に表示し、バックグラウンドでレシピと同じ `generate_world` ゲートを使って
検証します。表示するのは最新の結果だけです。状態表示でエラーと生成した指示を確認してください。
到達不能としてゴールを除外したランドマークは赤くなります。拒否したレイアウトでは、
同じ試行を `MAX_ATTEMPTS` 回繰り返さずに結果を報告します。

**Save** は開いたファイルに上書き保存し、ゲートが拒否するドキュメントは保存しません。そのため保存済みファイルは必ず読み込みと生成ができます。カタログの既定値に戻したフィールドは省略するので、変更していないエクスポート済みドキュメントはバイト単位で同一です。手書きのファイルはエクスポーターの書式に整えます。

!!! warning
    エディターは `127.0.0.1` で待ち受けます。ポートに接続できる人は誰でもドキュメントを編集・上書きできるため、`--host 0.0.0.0` は信頼できるネットワークでのみ使用してください。SSH 経由ではポート転送を使ってください。
