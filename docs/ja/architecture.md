<!-- translation-source: e9a353bf8687a52c51e3c36babfc1afdf3072e03 -->
<!-- translation-source-sha256: 6e4bc1f670f142aa16ddf348063512614915fe0eb0becc2323e7ae87464c01e5 -->
# アーキテクチャ {#architecture}

利用時に必要なレシピ、ワールド、エピソード、ポリシーの関係は
[基本概念](concepts.md)を参照してください。このページでは、実装の設計判断と
パッケージ構造を説明します。

## 設計原則 {#design-principles}

このシステムは、最初に決めた8つの方針に従っています。これらはコードが現在の構造になっている*理由*を説明します。

1. **2.5D — フットプリントを唯一の正とする。** ワールドは2D多角形（高さと意味情報を付加）の集合で、3D は描画のためだけに押し出して作ります。同じエンティティから、*衝突*、*LiDAR*、*表示*、*意味情報*（指示 / フロアマップ / ランドマークとの関連付け）、*ナビゲーション*（ゴールのサンプリングと経路計画用の自由空間）という5種類の*用途別*形状を導出し、区別して保持します。エンティティごとの `collidable`、`lidar_visible`、`camera_visible`、`floorplan_visible` フラグで使用を制御します。物理エンジンは使わず、単輪車モデルの運動学的積分と円対多角形の衝突判定（shapely）を使用します。LiDAR はベクトル化したレイと線分の交差判定です。
2. **単一プロセス、同期実行。** 単純な `action = policy(obs, info)` ループです。シミュレーション時間を実時間から切り離しているため、遅い方策でも制御周期は変わりません。物理の `dt = 0.05 s` と制御周期 `0.2 s`（`frame_skip = 4`）は別々です。
3. **ROS に依存しないコアと薄いブリッジ。** コアは `rclpy` を一切インポートしません。ROS 2 はコアを実時間で動かすブリッジで、`/clock /odom /tf /scan /map` を配信し、`/cmd_vel` を購読します。マップは真値の占有グリッドを `map_server` に渡し（SLAM なし）、自己位置も真値です。オラクルは純粋な Python A*、`Nav2PlanOracle`、`Nav2ClosedLoopOracle` の3段階です。
4. **決定性とカスタマイズ性。** 同一の `(recipe, config, seed)` ⇒ 同一のワールドです（グローバル RNG なし）。カスタマイズは、レシピ設定の上書き、生成した `World` の Python での編集、YAML にシリアライズして手で編集、の3通りです。
5. **5つのレシピ。** supermarket（屋内、約30×20&nbsp;m）、mall（屋内、約60×40&nbsp;m）、plaza（屋外、約80×60&nbsp;m）、hospital（屋内、約40×25&nbsp;m）、restaurant（屋内、約26×21&nbsp;m）です。ワールド内で移動可能領域を明示し、生成時に連結性を確認して、失敗時は再試行します。supermarket、hospital、restaurant の3つは、*すべての*構造位置を設定から導出するため、シードで動線が変わらず、グラフをスケルトン化に任せずに[ナビゲーショングラフのヒント](env-api.md)を提供できます。
   <br>これらは、プランナーが実際に扱う*自由空間の形*が異なるようにも選んでいます。平行な通路が並ぶ櫛形（supermarket）、廊下から部屋が分岐する形（mall、hospital）、開けた広場（plaza）、そして restaurant はテーブルの島による本来の2次元**格子**です。格子では2点間の多くの経路長がほぼ等しく、単一の障害物が決定的にはなりません。そのヒントは、hospital の3つに対して25の独立した閉路を持ちます。テーブルはサイズ別に列を分け、入口付近に2人席、中央に4人席、奥に6人席を置きます。実際の飲食店の配置にならい、列ごとにロボットが通る隙間は変わりますが、縦方向の間隔と通路はまっすぐに保ちます。また restaurant は唯一の**行き止まり**を持つワールドです。厨房と客席の間には長さ14&nbsp;m の配膳カウンターがあり、東端の隙間が唯一の入口なので、経路計画では入ってから戻り出ることを考える必要があります。
   <br>`World.spawn` は、移動可能な自由空間を縮小した領域から一様ランダムに選ぶ姿勢です（`gen/common.py::random_free_pose`）。散在物を置く前に `named_rng(seed, "spawn", attempt)` から抽選し、その後、散在物用の乱数ストリームがゴール姿勢と同様に開始姿勢を避けます。そのため各シードは引き続き、決定的な `(start, goal)` の組をちょうど1つ生成します。すでに `--seeds N` を反復する評価ループ（例: `pixi run oracle-eval`）は、スクリプトを変えずにワールドごとにランダム化された開始・ゴールの組を得られます。ゴール候補をエピソードの候補集合に入れるのは、開始位置からの実際の A* 経路長が `MIN_START_GOAL_PATH_LENGTH`（`gen/validate.py`）以上の場合だけです。壁で迂回が必要になるため、直線距離では判定しません。これにより、どのシードでも自明に短いエピソードを避けます。
6. **ヘッドレスなサーバー側描画。** `render(camera_pose, camera_model) -> rgb` の抽象化の背後に pyrender + EGL を置き、コアはレンダラーに依存しません。画像を使う方策の sim-to-real ギャップを縮めるため、テクスチャや空・太陽などの視覚表現に注力しています。魚眼は広角描画の後処理による近似です。
7. **可視化に viser を使用。** 対話的ですが、読み取り専用の鏡であり、シミュレーションは依存しません。ビューアーは環境を直接操作せず、コマンド（`{"type": "set_goal", …}`）をキューに積み、`env.apply_command()` を通して適用します。
8. **2つの形式のフロアマップ。** 画像（人向けの `floor_map_rgb`、学習向けの `floor_map_semantic`）と、位相的な**ナビゲーショングラフ**（JSON にシリアライズ可能な `networkx.Graph`）です。グラフの導出ではレシピが提供する構造を優先し、なければ自由空間のスケルトンにフォールバックします。

## レイヤー構造とコンポジションルート {#layering-the-composition-root}

パッケージは下から積み重ね、重い依存関係は末端で遅延インポートします。関心事を結線するのは、エントリーポイントのスクリプトと runners のファクトリーだけです。

```mermaid
flowchart BT
  subgraph root[" "]
    run_sim["<b>scripts/run_sim.py</b><br/>composition root · loop · CLI"]
    runners["<b>runners.py</b><br/>env / policy / bridge factory"]
  end
  subgraph leaves[" "]
    oracle["<b>oracle</b><br/>A* + pursuit"]
    policy["<b>policy</b><br/>OmniVLA · VLM"]
    ros["<b>ros</b><br/>bridge · Nav2"]
    render["<b>render</b><br/>pyrender/EGL"]
    viz["<b>viz</b><br/>viser"]
  end
  env["<b>env</b><br/>WaymarkEnv · actions"]
  subgraph genmaps[" "]
    gen["<b>gen</b><br/>recipes · catalog · instructions"]
    maps["<b>maps</b><br/>occupancy · A* · floor map · nav graph"]
  end
  core["<b>core</b><br/>types · world index · collision · lidar · frames · rng · serialization"]
  core --> genmaps
  genmaps --> env
  env -- "depend on" --> leaves
  leaves -- "builds & drives" --> root
```

<p class="caption">core / gen / maps / env は torch、ROS、GL に依存しません。oracle · policy · ros · render · viz はその上にあり、run_sim.py + runners.py が組み合わせます。</p>

## 1つの形状から多くの表現を導出する {#one-geometry-many-derivations}

下流の表現はすべて同じ2Dフットプリントから計算するため、構造上、互いに整合します。

```mermaid
flowchart TB
  world["<b>World = 2D footprints</b><br/>polygon + height + semantics + per-use flags"]
  world --> collision["<b>collision</b><br/>circle vs polygon, rollback"]
  world --> lidar["<b>2D LiDAR</b><br/>ray vs segments"]
  world --> grid["<b>occupancy grid</b><br/>A* · Nav2 map"]
  world --> floormap["<b>floor map</b><br/>RGB · semantic · nav graph"]
  world --> render3d["<b>3D render</b><br/>extrusion + render-time architecture"]
```

## 看板 — カメラに映るエンティティの識別情報 {#signage-entity-identity-in-the-camera}

識別情報を持つエンティティは単に色分けするだけでなく、描画画像で読み取れるようになっています。mall の全店舗（16業種）、plaza の建物（`gen/recipes/genres.py` の16業種からシードごとに割り当て、ランドマークとして指示に関連付け）、hospital の診療科の部屋（12診療科を重複なしで抽選し、どの部屋名も指示の参照に利用可能）、キオスク（6種）、supermarket の棚（8部門）、冷蔵ケースに、**カメラ専用の看板**を付けます。看板はフットプリントのすぐ外に配置したテクスチャ付き四角形です（`render/signs.py`）。各エンティティには腰の高さの看板（z&nbsp;≈&nbsp;0.35–0.95&nbsp;m、約0.7&nbsp;m 離れた `goal_rgb` カメラから読める）と、廊下・広場の距離から読む高い位置のファシア看板または吊り看板を付けます。看板の文字は描画時に `(category, names, semantics)` から決め、DejaVuSans（`render/text.py`、**英語のみ** — 同梱フォントに CJK はないため、日本語名は指示とフロアマップのラベルで利用可能）で描きます。日本語のフロアマップラベルには Matplotlib で CJK 対応フォントの設定が必要です。既定の DejaVu Sans では文字が欠ける場合があります。看板は*表示*用途の形状だけに存在し、衝突、LiDAR、占有情報、ナビゲーションには含めず、シリアライズしたワールドもバイト単位で変わりません。viser ビューアーはマテリアルを維持する GLB 経路で看板の四角形を渡すため、ブラウザーでも同じ文字が読めます。ゴール検証ではさらに、ロボット半径を超える余裕（`gen/validate.py` の `GOAL_CLEARANCE_MARGIN`）を要求し、追従制御器が安定して入れない隙間に押し込まれたゴールを除外します。

## モジュール一覧 {#module-map}

| パッケージ | 責務 | 主なシンボル |
|---|---|---|
| `core/` | ワールドモデルと物理プリミティブ（numpy 1.x/2.x に対応） | `types`（`Entity`、`PolygonSpec`、`GoalSpec`、`Instruction`、`GraphSpec`、`World`）、`WorldGeometryIndex`（shapely STRtree）、`CollisionChecker`（ロールバック）、`Lidar`、`kinematics`（`unicycle_step`、`wrap_angle`）、`frames`、`rng`、`serialization` |
| `gen/` | ワールドの手続き生成（レシピ、カタログ、指示） | `generate_world`、`recipes/`（supermarket · mall · plaza · hospital · restaurant）、`recipes/genres.py`（建物・キオスクの語彙）、`recipes/palettes.py`（外装とファシアの配色）、`common.place_clutter`、`AssetCatalog`、`InstructionGenerator`（en/ja、常に曖昧さのない指示）、`mesh_assets`、`texture_assets`（写真 PBR のマニフェスト）、`validate_world` |
| `maps/` | 空間表現の導出 | `OccupancyGrid`（`from_world`/`inflated`/`astar`/`save_ros`）、`build_nav_graph`、`skeleton_graph`、`FloorMapRenderer` |
| `env/` | Gymnasium 環境 | `WaymarkEnv`、`PurePursuit`、`parse_action` |
| `oracle/` | 方策プロトコルと特権情報を使うオラクル | `Policy`（Protocol）、`BasePolicy`、`AStarOracle` |
| `policy/` | 学習済み方策（torch / openai は遅延読み込み） | `OmniVLAPolicy`、`omnivla_adapters`、`_prismatic_loader`、`vlm_nav`（`VLMNavPolicy`） |
| `render/` | pyrender/EGL によるオフスクリーン描画 | `Renderer`、`RenderConfig` / `QualityPreset`、`CameraModel`。[描画レイヤー・制約・ソースモジュール](rendering.md#photorealism) |
| `viz/` | ブラウザービューアーとワールドドキュメントエディター | `VizServer`、`WorldEditor` |
| `ros/` | ROS 2 ブリッジと Nav2 オラクル | `SimBridge`、`conversions`、`Nav2PlanOracle`、`Nav2ClosedLoopOracle` |
| `config.py` | 実行時の設定（凍結データクラス） | `SimConfig`、`ObsConfig`、`LidarConfig` |
| `runners.py` | 環境・方策・ブリッジの共通の結線 | `POLICIES`、`make_env`、`setup_ros_bridge`、`make_policy` |
