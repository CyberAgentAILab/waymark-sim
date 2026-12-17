<!-- translation-source: 30a1913e7272d596b8506b5638427759e863a395 -->
<!-- translation-source-sha256: 886a44f3347973a370cdb5c44b8ee193bf1a7be0ef3c086cd3755bd50243c105 -->
# ユーザーガイド {#user-guide}

実験の目的から手順を選び、詳しい仕様はリンク先で確認してください。
まず[クイックスタート](quick-start.md)に従い default の pixi 環境を用意します。
シェルコマンドはリポジトリのルートで実行します。Python の例はファイルに保存し、
`pixi run python path/to/example.py` で実行してください。

| やりたいこと | 手順 |
|---|---|
| ロボットのカメラ画像を使う | [画像観測を使う](#image-observations) |
| 指示の目的地を固定する | [目的地を固定する](#pin-a-destination) |
| seed を変えてエピソードを比較する | [seed を比較する](#compare-seeds) |
| 一つの固定レイアウトを編集する | [レイアウトを編集する](#edit-a-layout) |
| 自分のポリシーで環境を動かす | [ポリシーを接続する](#connect-a-policy) |

## 画像観測を使う {#image-observations}

**前提:** ビューアーなしでも動作する GL バックエンドが必要です。`ObsConfig` で
カメラのキーを選び、`RenderConfig` でカメラの設定を渡します。この例は前方画像と
言語指示のみを観測とし、真値の姿勢・相対目的地・地図を観測辞書から除外します。

<!-- not executed: requires a working GL backend; verified separately -->
<!-- pytest.mark.skip -->
```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv
from waymark_sim.render.config import RenderConfig

observations = ObsConfig(
    lidar=False, pose=False, goal_local=False,
    front_rgb=True, instruction=True,
)
env = WaymarkEnv(
    recipe="supermarket",
    obs_config=observations,
    render_config=RenderConfig(width=160, height=120, quality="fast"),
)
try:
    observation, info = env.reset(seed=0)
    assert set(observation) == {"front_rgb", "instruction"}
    assert observation["front_rgb"].shape == (120, 160, 3)
    assert observation["front_rgb"].dtype.name == "uint8"
    observation, reward, terminated, truncated, info = env.step([0.0, 0.0])
finally:
    env.close()
```

結果は符号なしバイトの `120 × 160` RGB 配列と指示文字列です。
ゼロの行動で移動を要求せずに1制御周期進めます。この例は目的地へ走行しません。
`info` には特権的な診断情報が残るため、学習済みポリシーには実験で許可した入力だけを渡します。

バックエンドの用意は[プラットフォーム要件](getting-started.md#quirks)を参照してください。
確認済みの WSLg 環境では、[設定した pixi shell](recipes.md#wslg-reproduction) 内で
`python path/to/example.py` を実行します。clean-env タスクは継承した環境変数を除去します。
その他のカメラキーは[観測スキーマ](env-api.md#observation-schema)、
解像度・品質は[描画設定](configuration.md#rendering)を参照してください。

## 目的地を固定する {#pin-a-destination}

**前提:** default 環境を使い、GL やダウンロード済みアセットは不要です。
`instruction_target` はレシピやワールドドキュメント内のランドマーク entity の id です。
restaurant の `kitchen_prep_1` は盛り付け台です。これを固定すると同じ entity が指示の
対象になりますが、seed によってレイアウトや指示文は変わり得ます。

```python
from waymark_sim.config import ObsConfig
from waymark_sim.env import WaymarkEnv

env = WaymarkEnv(
    recipe="restaurant",
    config={"instruction_target": "kitchen_prep_1"},
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
)
try:
    for seed in (0, 1):
        observation, info = env.reset(seed=seed)
        assert env.goal.entity_id == "kitchen_prep_1"
        print(seed, observation["instruction"])
finally:
    env.close()
```

両エピソードとも盛り付け台が対象ですが、表示する指示文は異なることがあります。
`env.goal` の assertion は診断用で、ポリシー入力ではありません。対象が存在しない、
到達不能、または一意に説明できない場合は、別のランドマークを選ばず生成に失敗します。
[ワールドドキュメントのキー](world-document.md#top-level-keys)も参照してください。

実行中のエピソードで変更するには、
[`apply_command`](env-api.md#interactive-commands-apply_commandcmd) の `set_goal` を使います。
これは数値の目的地を変更しますが、言語指示を書き換えません。必要なタスクでは
`set_instruction` も別に指定します。次の reset で、ワールドが生成した目的地と指示に戻ります。

## seed を比較する {#compare-seeds}

**前提:** default 環境を使います。以下のカメラなしの A* 評価は GL や任意のポリシー環境を必要としません。

```bash
pixi run oracle-eval -- --recipes supermarket --seeds 3 --out out/user-guide/eval --save-all
```

seed **0、1、2** を実行し、集計指標を `out/user-guide/eval/report.json` に、
各 seed の軌跡 PNG を `out/user-guide/eval/supermarket/` に保存します。
コンソールには各 seed の成功、ステップ数、SPL、衝突数が表示されます。
集計だけでなく seed ごとの走行も比較してください。`--seeds 3` は seed 番号3ではなく件数です。

これは真値の姿勢・目的地・占有グリッドを使う**特権的な A* オラクル**です。
画像・言語ポリシーの性能を示す評価ではなく、動作確認です。
比較時はコードの revision、レシピ設定、ポリシー設定、seed のリスト、アセット入力を固定します。
seed だけでバージョンを越えた再現性は保証されません。
[指標の定義と記録済みの評価](results.md)および
[再現可能な比較](concepts.md#seeds-and-repeatable-comparisons)を参照してください。

## レイアウトを編集する {#edit-a-layout}

**前提:** default 環境とエディター用のブラウザーが必要です。平面図のプレビューと
エディターはカメラのレンダラーを使いません。
restaurant のレイアウトをエクスポートし、既存エディターで開きます。

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-editor -- out/world_document/world_document.yaml
```

<http://127.0.0.1:8080> を開き、設備を移動し、検証に成功してから保存します。
Ctrl+C でエディターを停止した後、保存したファイルを検証します。

```bash
pixi run world-document -- --document out/world_document/world_document.yaml --json
```

`ok: true`、`stage: "ok"` になることを確認します。JSON にはプレビューのファイルも含まれます。
拒否された編集はエラーが表示され、修正してから使う必要があります。
検証済みファイルを `generate_from_document` でロードし、レシピの代わりに固定ワールドを
`WaymarkEnv` へ渡します。

<!-- not executed: requires the world document saved by the preceding shell commands; verified separately -->
<!-- pytest.mark.skip -->
```python
from pathlib import Path

from waymark_sim.env import WaymarkEnv
from waymark_sim.gen.world_document import document_from_yaml, generate_from_document

document = document_from_yaml(Path("out/world_document/world_document.yaml").read_text())
world = generate_from_document(document, seed=0)
env = WaymarkEnv(world=world)
try:
    observation, info = env.reset(seed=0)
    assert env.get_world() is world
finally:
    env.close()
```

reset はロード済みのレイアウトを使います。上の生成 seed は派生する指示の詳細を選ぶもので、
YAML 内に保存された seed ではありません。これはカタログ相対のワールドドキュメントであり、
`World` 全体のスナップショットとは異なります。
[エディターの操作](env-api.md#world-editor)と[形式・制約](world-document.md)を参照してください。

## ポリシーを接続する {#connect-a-policy}

**前提:** default 環境を使います。この最小例は LiDAR と指示だけを使い、GL は不要です。
ポリシーは `reset` と `__call__` を実装し、速度行動または waypoint を返します。
この停止ポリシーは接続を確認する実行可能な例です。行動の計算を自分のアルゴリズムに置き換えてください。

```python
from waymark_sim.config import ObsConfig, SimConfig
from waymark_sim.env import WaymarkEnv


class StationaryPolicy:
    def reset(self, observation, info) -> None:
        return None

    def __call__(self, observation, info) -> list[float]:
        return [0.0, 0.0]


env = WaymarkEnv(
    obs_config=ObsConfig(pose=False, goal_local=False, instruction=True),
    sim_config=SimConfig(max_episode_steps=3),
)
try:
    observation, info = env.reset(seed=0)
    policy = StationaryPolicy()
    policy.reset(observation, {})
    terminated = truncated = False
    while not (terminated or truncated):
        action = policy(observation, {})
        observation, reward, terminated, truncated, info = env.step(action)
    assert truncated
finally:
    env.close()
```

走行せず3ステップで truncated になりループを終了します。
ポリシーには意図的に空の辞書を渡しています。対応する観測を無効にしても、環境の `info` には
真値の姿勢、基準経路長、reset 時のナビゲーションデータが含まれます。
許可する観測を明示的に選び、実験で認めていない診断用 `info` を画像・言語ポリシーに渡さないでください。

速度の単位と waypoint 行動は[行動](env-api.md#actions)、ポリシーの契約、任意の
リソース管理フック、組み込みの連携は[ポリシー](policies.md)を参照してください。
`terminated` と `truncated` の両方を確認し、終了時は必ず環境を close します。
