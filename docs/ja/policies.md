<!-- translation-source: 1a4852bf2bf7a9916737e13514ba27163c6d4da7 -->
<!-- translation-source-sha256: 8bfd899279dfa06f26a6f61666ca31c4e8d42251546915c008e443c957e50044 -->

# ポリシー {#policies}

入力を明示的に制限した接続の実行例は、
[ポリシーを接続する](user-guide.md#connect-a-policy)を参照してください。

すべてのポリシーは同じ構造的契約を満たします。`run_sim.py` は経路表示、後片付け、ゴールの処理、
停止理由の表示にオプションのフックを使います。

```text
class Policy(Protocol):
    def reset(self, obs, info) -> None: ...
    def __call__(self, obs, info):        # -> (v, omega) or {"mode": "waypoints", ...}

class BasePolicy:                          # optional viz / lifecycle hooks
    planned_path -> np.ndarray | None      # path to draw; None => use env.active_path
    cancel()                               # release external resources (Nav2 goals)
    ignores_env_goal -> bool               # let the policy handle goal input and stopping
    hold_reason -> str | None              # reason to display while holding
    failure -> str | None                  # failure that ends an unattended run
```

この契約に対応する環境側の使い方は、[Env API の目的別索引](env-api.md#find-an-api-by-task)と
[reset/step の最小ループ](env-api.md#minimal-episode-loop)を参照してください。
許可する観測を明示的に選んでください。`info` 引数には特権的な診断情報も含まれます。

## runners ファクトリ {#the-runners-factory}

`runners.py` が環境、ポリシー、ブリッジを接続する唯一の場所です。重いインポートは呼び出し時まで遅延させ、
インポート時には torch と ROS を必要としません。

| シンボル | 役割 |
|---|---|
| `POLICIES` | `("astar", "omnivla", "vlm", "nav2-plan", "nav2-closed")` |
| `make_env(recipe, *, camera, policy, max_lin_vel, lang, quality)` | 環境を構築します。`camera=True` は `RenderConfig` を追加し、指示の観測を有効にします。OmniVLA は毎ステップ `front_rgb/goal_rgb` を観測し、VLM はモデルに問い合わせるときに前方画像を描画します。ビューアーは `env.camera_frame` で描画できます。`max_lin_vel` の既定値は OmniVLA が 0.5、その他が 1.0 です。`quality` の既定値は `"high"` です。 |
| `setup_ros_bridge(env, export_map)` | Nav2 用の占有グリッドを出力し、rclpy を初期化し、環境を `SimBridge` で包みます（ROS は遅延インポート）。 |
| `make_policy(name, *, env, bridge, options)` | 名前からポリシーを構築し、torch / openai / rclpy のインポートを遅延させます。`options` は `PolicyOptions(checkpoint, goal_modality, replan_every, vlm_options)` で、各ポリシーは自分のフィールドだけを読みます。 |

## 5 つのポリシー {#the-five-policies}

| ポリシー | 環境 | 駆動方法 |
|---|---|---|
| `astar` | default | 真値にアクセスする純 Python オラクル。膨張した真値グリッドでの A*、見通し判定による平滑化、pure pursuit を組み合わせ、停止・衝突からの復帰も行います。追加依存を要しない性能上限として使え、`planned_path` を公開します。 |
| `nav2-plan` | ros / full | **Phase A**: Nav2 の `planner_server`（`ComputePathToPose`）から大域経路を取得し、シミュレータ内の pure pursuit で追従します。 |
| `nav2-closed` | ros / full | **Phase B**: Nav2 の `controller_server`（RegulatedPurePursuit、`FollowPath`）が `/cmd_vel` を配信し、ブリッジがシミュレータに戻す完全な閉ループです。コントローラーの衝突チェックが、弧を描く途中で棚の角に当たりそうなときにロボットを止めます。中断した場合、ポリシーは後退して再計画します。 |
| `omnivla` | omnivla / full | 7B OpenVLA-OFT モデルです。ウェイポイントのチャンクを出力し、環境の追従器で追います（後述）。 |
| `vlm` | vlm / full | API の背後にある視覚言語モデルが姿勢を 1 つずつ指定し、A\* と pure pursuit がそこまで走行します（[VLM ナビゲーション](#vlm-navigation)を参照）。 |

ロボットが A* の追加膨張マージン内にいる場合、`astar` と `vlm` は最寄りの空きセルから
探索し、返す経路の先頭に実際のロボット位置を残します。VLM の到達可能性判定も同じ始点を使います。

## デモ：各ポリシーのゴールへの移動 {#demos}

別のレシピ・シードを録画し、公開デモ以外の場所へ保存する手順は
[録画と結果共有](recording.md)を参照してください。

`supermarket` レシピで各ポリシーがゴールに到達する短いヘッドレス動画です。
ロボットメッシュ、ゴールのビーコン、計画経路（オレンジ）、走行軌跡（青緑）を 3D シーンに描画しています。
`pixi run capture-astar` / `pixi run -e omnivla capture-omnivla` /
`pixi run -e full capture-nav2` / `pixi run -e vlm capture-vlm` で再現できます。

<div class="demo-grid" markdown>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="../img/demo_astar.mp4" type="video/mp4">
    <img src="../img/demo_astar.gif" alt="A* オラクルのデモ">
  </video>
  <figcaption><b>A* オラクル</b> — 膨張グリッドでの A* + pure pursuit。シード 0。</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="../img/demo_omnivla.mp4" type="video/mp4">
    <img src="../img/demo_omnivla.gif" alt="OmniVLA のデモ">
  </video>
  <figcaption><b>OmniVLA</b>（姿勢ゴール）— 7B モデルがウェイポイントのチャンクを逐次出力。シード 2。</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="../img/demo_nav2.mp4" type="video/mp4">
    <img src="../img/demo_nav2.gif" alt="Nav2 閉ループのデモ">
  </video>
  <figcaption><b>Nav2</b> 閉ループ — Nav2 のコントローラが <code>/cmd_vel</code> で駆動。シード 1。</figcaption>
</figure>
<figure class="demo" markdown>
  <video autoplay loop muted playsinline>
    <source src="../img/demo_vlm.mp4" type="video/mp4">
    <img src="../img/demo_vlm.gif" alt="VLM ナビゲーションのデモ">
  </video>
  <figcaption><b>VLM</b> — モデルが姿勢を指定し、A* と pure pursuit がそこまで走行。OpenAI backend。シード 1。</figcaption>
</figure>
</div>

!!! note
    キャプションにはエピソードの言語指示を示していますが、この OmniVLA は**姿勢**ゴールで条件付けしています。
    言語モダリティはシミュレーションと実世界の見た目の差に制約される一方
    （[OmniVLA](https://github.com/NHirose/OmniVLA)参照）、姿勢ゴールではこの環境で安定して到達できます。
    VLM にもキャプションの文は渡しません。渡すのはゴールのランドマークから作る `Go to {ref}.` です
    （[VLM ナビゲーション](#vlm-navigation)を参照）。モデルの回答は実行ごとに変わることがあるので、
    同じシードを再実行しても別の場所で終わる場合があります。

## OmniVLA の詳細 {#omnivla-deep-dive}

OmniVLA は同じプロトコルで交換可能なポリシーとして動作します。`front_rgb` と、
ゴールモダリティに応じた `goal_rgb` / `instruction` / `goal_local` を入力し、
`waypoints` 行動を返します。

<!-- not executed: requires a configured camera env, GPU and checkpoint -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.policy import OmniVLAPolicy

policy = OmniVLAPolicy(goal_modality="language", replan_every=4)
obs, info = env.reset(seed=0)
policy.reset(obs, info)
action = policy(obs, info)     # {"mode": "waypoints", "waypoints": (8, 3)}
```

### 学習用スタックなしで prismatic を読み込む {#loading-prismatic-without-the-training-stack}

サブモジュールは変更せず、**pip インストールもしません**。通常 `prismatic.*` をインポートすると、
パッケージの `__init__` が tensorflow / dlimp / wandb / lerobot を読み込みます。
`_prismatic_loader.install_prismatic()` はサブモジュールを `sys.path` に追加し、問題となる
8 パッケージに対してパスのみを持つスタブモジュールを事前登録します。これにより、実際に読み込むのは
推論経路の末端モジュール（torch / timm / tokenizers / transformers）だけになります。

### ゴールのモダリティ {#goal-modalities}

`goal_modality ∈ {language, image, pose, language+pose, image+pose}` はそれぞれ
OmniVLA の整数 ID（`language→7, image→6, pose→4, language+pose→8, image+pose→5`）に対応します。
クリックしたゴールは `goal_local` / `goal_rgb` をその場で更新するため、姿勢・画像モダリティはそれに追従します。
言語は指示から設定します。

### ゴール姿勢のエンコード {#goal-pose-encoding}

環境の `goal_local = [x_forward, y_left, Δyaw]` を、距離を 30 m にクリップしてから
OmniVLA の 4 成分ベクトルに変換します。モデルのウェイポイントと同じ x 前方 / y 左方の規約です。

```text
# waymark_sim.policy.omnivla_adapters.to_omnivla_goal_pose — s = 0.1 m
[ forward / s,  left / s,  cos(Δyaw),  sin(Δyaw) ]
```

!!! note
    これは**同梱コード**の動作です。初期の設計ドキュメントには最初の 2 成分を
    `[left/s, -forward/s, …]` とする例がありましたが、実装から 90° 回転しています。
    上記のコードを正とします。

### ウェイポイント出力 {#waypoint-output}

モデルは 0.1 m 単位の `[dx, dy, cos, sin]` からなる `(8, 4)` チャンクを出力します。
アダプタは `xy` を 0.1 倍し、`yaw = atan2(sin, cos)` を求めて環境の `waypoints` 行動にします。
順伝播は `replan_every` ステップごとに行い、その間は環境の追従器が直前のチャンクを追います。
衝突時は `recovery_steps` の間後退してから再計画します。

## VLM ナビゲーション {#vlm-navigation}

`vlm` ポリシーは、視覚言語モデルに行き先を尋ねます。前方カメラのフレーム、ゴール、エピソード開始からの
オドメトリ、モデル自身のこれまでの回答を送り、モデルはロボットの現在の機体座標で姿勢を 1 つ答えます。
その姿勢まで A\* と pure pursuit（`astar` と同じ経路計画と追従）で走行し、指定された向きまでその場で
旋回します。走行ポリシーは社内の `mapless-vlm-nav` プロジェクトから移植し、元のプロンプトを使っています。パッケージは `src/waymark_sim/policy/vlm_nav/` です。

各バックエンドは、エンドポイント、キー、モデルを git 管理外の自身の env ファイルからのみ読みます。
export した `VLM_*` は無視するので、キーが別のバックエンドのエンドポイントに届くことはありません。

```bash
pixi install -e vlm
cp configs/env/openai.env.example configs/env/openai.env   # then fill it in
pixi run -e vlm sim-vlm -- --vlm-backend openai --vlm-map summary-image
```

リクエストは設定したエンドポイントに送られ、料金が発生することがあります。リクエストごとに、姿勢、判定、
トークン数、応答時間、理由を出力します。

| オプション | 値 | 意味 |
|---|---|---|
| `--vlm-backend` | `qwen`（既定）、`openai` | 自前の vLLM Chat Completions / OpenAI Responses API。設定は `configs/env/<backend>.env` |
| `--vlm-map` | `summary-image`（既定）、`raw-yaml`、`none` | 要約 YAML と格子付きの俯瞰地図 / ワールドファイル / 地図なし。地図からスポーン、ゴール、指示、経路を除きます。`raw-yaml` では設定で指定したゴール ID（`config.instruction_target`）も除きます。`none` では結果が大きく悪化します |
| `--vlm-thinking` | `off`（既定）、`on` | Qwen の `enable_thinking`。OpenAI では reasoning effort の `low` / `medium`（要約つき） |
| `--vlm-record` / `--vlm-replay` | JSONL ファイルのパス | 実 API の応答を記録するか、ローカルで再生します。[VLM 応答を記録・再生する](recording.md#record-and-replay-vlm-replies)を参照してください。 |

**伝える内容。** 環境の指示はランダムな言い回しの文で、ゴールに修飾が付くこともあります。そのためモデルには、
ゴールのランドマークを指す参照表現だけを `Go to {ref}.` の形（例: `Go to the frozen food shelf.`）で渡します。
ゴールにランドマークがない場合や、一意な参照表現がない場合は、環境の文をそのまま渡します。**Language**
フォルダに入力した指示は、自動生成された文と同じ場合も入力のまま送ります。空欄を送信すると自動指示へ戻ります。

**問い合わせるタイミング。** 最初のステップ、前回の姿勢と向きに到達したとき、25 ステップ進捗がないとき、
1 回の判断の全候補が拒否された次のステップです。経路計画が拒否した姿勢は理由とともにモデルへ返し、
最大 3 回まで聞き直します。近くの空き地点へ動かすことはしません。

**停止するタイミング。** モデルが `arrived: true` と答えた、自動指示のゴールに到達した、現在の指示で
40 リクエストを使った、のいずれかで、ロボットは静止し、以後リクエストを送りません。
エンドポイントへの送信を再送も含めて数えます。接続エラー、タイムアウト、レート制限、サーバーエラーでは最大 2 回再送します。
自動指示でゴールに到達するのは、`info["success"]` が真になるか、
ゴールのランドマークのフットプリントから 1&nbsp;m 以内で、その一部が 100° のカメラ視野に入ることです。
手入力した指示での正常停止は、`arrived` または上限への到達です。ビューアーでは静止中も mode は
`vlm` のままで、理由をステータス行の下に表示します。このポリシーでは `SUCCESS` を表示しません。
エピソードをリセットするか、指示の文面または出所が切り替わると、40 リクエストの枠を更新します。
`run_sim.py --headless` では、正常に停止すると終了コード 0 で終了し、`--record` を指定した場合は軌跡を保存します。

**失敗したとき。** エンドポイントが失敗するか、モデルがスキーマ外の応答を返すと、ロボットは静止し、
ビューアーのステータス行の下に理由を表示します。エラーの全文は端末に出ます。やり直すには、エピソードをリセットするか
新しい指示を送ります。一時的な失敗以外は再送しません。ビューアーのない実行（`--headless`、`capture_demo.py`）は、
静止せず非ゼロで終了します。

!!! warning "制限"
    - リクエスト中は制御ループが止まるため、応答が届くまでビューアーの更新と操作も止まります。
      シミュレーション時間も待つので、モデルが遅くても制御周期は変わりません。
    - このポリシーでは床をクリックしても何も起きません。ゴールは指示文なので、ゴールも mode も変わらず、
      リクエストも始まりません。ゴールを変更するには **Language** フォルダを使います。
    - モデルに地図座標上の位置は伝えませんが、経路計画は真値の占有格子を使います。
    - プロンプトには "indoors" とあり、`plaza` レシピとは合いません。
    - 結果は `mapless-vlm-nav` の表と直接比較できません。あちらの評価は固定エピソードを使い、`arrived`
      では止まりません。また、ここでの `info["success"]` は環境の 0.5&nbsp;m のゴール判定のままです。
