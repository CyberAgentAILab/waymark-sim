<!-- translation-source: 86608bb1644293b1d0290fdba79fce97a10cb77d -->
<!-- translation-source-sha256: b839156c97621f78d25c0aed2260c0b4b4f16e4a70c5fea2b64ee1305df7dd05 -->

# 対話操作 {#interactive-play}

対話的にゴールを設定し、各ポリシーの移動を観察できます。構成を組み立てるエントリポイントは
`scripts/run_sim.py` で、viser ブラウザビューアは既定で有効です（ポート 8080）。

CLI のフラグ、Python の設定、ワールドのレイアウトの関係は
[設定リファレンス](configuration.md#cli-overrides)を参照してください。

GIF/MP4、数値の軌跡、共有に必要な再現情報は[録画と結果共有](recording.md)を参照してください。

## viser ビューア {#the-viser-viewer}

[![実際の supermarket ビューアー: 1 Episode、2 Control、3 Language、4 Camera、5 前方カメラ PiP、6 ロボットと床](../img/viewer-guide.svg)](../img/viewer-guide.svg)

supermarket、seed 0、A* ビューアー。ソフトウェア WebGL で撮影。前方カメラの PiP は別のオフスクリーン描画です。 画像を選ぶと原寸で確認できます。

| 番号 | 最初の操作 |
|---|---|
| 1 · Episode | シードを変更して **reset**。 |
| 2 · Control | `idle`、現在のポリシー（`astar`、`omnivla`、`nav2-closed` など）、v/ω スライダーで操作する `teleop` から選択。**stop** で idle に戻り、**show lidar** で赤い点群を切り替える。 |
| 3 · Language | 指示を入力し **send instruction** で言語条件付きポリシーの指示を上書き。 |
| 4 · Camera | **follow robot** の切替や追従視点の調整。 |
| 5 · front camera | 主画面を変えずにロボットからの視界を見る。 |
| 6 · Scene | 空いている床をクリックしてゴールを設定。赤い点は LiDAR。 |

シーンには地面、ワールドの角柱、GLB アセット、描画時の建築要素、ロボット、赤いゴール円柱、
オレンジの計画経路、赤い LiDAR 点群を表示します。オフスクリーン描画と同じ
[照明設定](rendering.md#photorealism)（HDRI 環境マップ、対応する方向光・点光源、
カスケードシャドウ、屋外の霧）を使います。

既定の三人称カメラはロボットの後ろを追従します。`follow robot` を無効にすると
自由な地図表示になります。スライダーで後方距離、高さ、注視点の高さ、方位角を調整できます。
マウスによる回転・ズームも設定に反映され、調整した相対位置で追従を続けます。

状態表示にはモード、ゴールまでの距離、実効ループ周波数 [Hz]、
SUCCESS / COLLISION を表示します。周波数は 25 ステップの移動平均で、正常時は公称の 5 Hz を示し、
いずれかの処理が制御周期を使い切った場合に低下します。`front_rgb` の観測を持たないポリシー（astar / vlm / nav2-*）では、
ブラウザ接続時のみ `--pip-hz`（既定 2 Hz）で必要に応じて PiP 画像を描画します。
0.2 s の制御周期に収まるよう、スーパーサンプリングと影のないプレビューを使います。
OmniVLA の PiP は、既に計算している `front_rgb` 観測をそのまま表示します。

## ゴールの設定 {#setting-a-goal}

**床をクリック**すると、クリックのレイを `z = 0` と交差させ、その点に進入方向を向いたゴールを配置し、
ポリシーを有効にして再計画します。Nav2 ポリシーを実行中なら、**RViz の「2D Goal Pose」**からも
`/goal_pose` を介してゴールを指定できます。両ビューアは `env.goal` を共有するため同期します。

## 実行例 {#run-scenarios}

### A* オラクル（default 環境） {#a-oracle-default-env}

```bash
pixi run sim                # open http://localhost:8080, click the floor
```

### OmniVLA（omnivla 環境、チェックポイントが必要） {#omnivla-omnivla-env-needs-the-checkpoint}

```bash
pixi run -e omnivla sim-omnivla                          # goal modality: pose
pixi run -e omnivla sim-omnivla --goal-modality language+pose
```

### VLM ナビゲーション（vlm 環境、エンドポイントが必要） {#vlm-navigation-vlm-env-needs-an-endpoint}

```bash
pixi run -e vlm sim-vlm -- --vlm-backend openai --vlm-map summary-image
```

先にエンドポイントを設定してください。ビューアーは既定で `idle` から始まります。
手入力の指示で走行するには、**Language** で指示を入力して **send instruction** を押し、
**Control → mode** を `vlm` に切り替えます。床クリックは無視されます。
[VLM ナビゲーション](policies.md#vlm-navigation)を参照してください。

### ブラウザで Nav2（full 環境、ターミナル 2 つ） {#nav2-in-the-browser-full-env-two-terminals}

```bash
pixi run -e full nav2                       # terminal 1: Nav2 stack
pixi run -e full sim-nav2                    # terminal 2: bridge + viser (closed loop)
pixi run -e full sim -- --policy nav2-plan   # lighter: global plan only, tracked in-sim
```

### RViz で Nav2（ros 環境、ターミナル 3 つ） {#nav2-in-rviz-ros-env-three-terminals}

```bash
pixi run -e ros bridge --interactive        # keeps the episode alive between goals
pixi run -e ros nav2
pixi run -e ros rviz                         # use the "2D Goal Pose" tool
```

同じ `ROS_DOMAIN_ID=42` の実行中の `sim-nav2` セッションに RViz を接続し、
同じシミュレーションを両ビューアで同時に観察することもできます。

## `run_sim.py` の引数 {#run_simpy-arguments}

`pixi run sim` では、スクリプトのフラグを `--` の後に指定します。
例: `pixi run sim -- --recipe mall --seed 3 --autopilot`。

| フラグ | 既定値 | 意味 |
|---|---|---|
| `--recipe` | `supermarket` | `mall`、`plaza`、`hospital`、`restaurant` も指定可能 |
| `--seed` | `0` | ワールド・エピソードのシード |
| `--policy` | `astar` | `astar` \| `omnivla` \| `vlm` \| `nav2-plan` \| `nav2-closed` |
| `--port` | `8080` | viser のポート |
| `--headless` | `off` | ビューアを無効化（`--record` / バッチ用） |
| `--goal-modality` | `pose` | OmniVLA のゴール条件 |
| `--checkpoint` | `None` | OmniVLA のチェックポイントディレクトリを上書き |
| `--replan-every` | `2` | OmniVLA の順伝播周期 |
| `--vlm-backend` | `qwen` | VLM のエンドポイント: `qwen` \| `openai` |
| `--vlm-map` | `summary-image` | VLM に見せる地図: `none` \| `raw-yaml` \| `summary-image` |
| `--vlm-thinking` | `off` | VLM の推論: `off` \| `on` |
| `--no-camera` | `off` | カメラ描画を無効化 |
| `--quality` | `high` | `fast` は影・スーパーサンプリング・建築要素を省略（[写実性](rendering.md#photorealism)参照） |
| `--export-map` | `out/ros_demo` | Nav2 用地図の出力ディレクトリ |
| `--speed` | `1.0` | 実時間に対する速度倍率 |
| `--record` | `None` | 姿勢と行動を `.npz` に保存 |
| `--timing` | `off` | 25 ステップごとに各処理の時間（policy · step · viz · pip · sleep）を表示 |
| `--pip-hz` | `2.0` | カメラ観測を使わないポリシーのビューア前方カメラ更新頻度（0 で無効） |
| `--max-steps` | `0` | ステップ数の上限（0 は上限なし）。VLM のヘッドレス実行は [正常停止](policies.md#vlm-navigation) でも終了します。 |
| `--autopilot` | `off` | ポリシーを有効にして開始 |

## ROS ブリッジ {#the-ros-bridge}

`SimBridge` は `/clock /odom /tf /scan /map`（真値 TF、SLAM/amcl なし）を配信し、
`/cmd_vel` と `/goal_pose` を購読します。Nav2 ポリシーでは同じプロセス内に作成されます。
Nav2 スタック（`scripts/ros/nav2_min.launch.py`）は `map_server` + `planner_server` +
`controller_server` + `lifecycle_manager` で構成し、amcl と bt_navigator は使いません。
