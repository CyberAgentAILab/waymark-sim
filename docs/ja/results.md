<!-- translation-source: bc27765d18c356948bb650f55c29c0cc822ac8fc -->
<!-- translation-source-sha256: 4b5cbe326ef1b4e55215128062a492237ad1d1b6136120cb3acc1a9826d1bdc2 -->

# 評価結果 {#evaluation-results}

最初に少数の seed で比較する手順は、
[seed を比較する](user-guide.md#compare-seeds)を参照してください。

この実行は、同梱する 5 つのレシピ上で既存の真値アクセス型 A* オラクルを測定したものです。
真の姿勢、ゴール、占有グリッドを使い、見通し判定による経路平滑化と pure pursuit で追従します。
知覚、指示理解、実世界への転移は評価していません。Nav2 と OmniVLA は
[ポリシーデモ](policies.md#demos)に登場しますが、ここでは評価していません。

## 測定結果 {#measured-results}

2026-12-09 に各レシピで **0–19（両端を含む）**のシードを 1 回ずつ評価しました。
レシピ設定の上書きはありません。100 エピソードすべてが成功し、記録された衝突はゼロでした。
[ホーム](index.md#result)の表は平均 SPL を小数第 4 位に丸めています。
[未改変の評価レポート](../results/oracle-report.json)には、丸め前の値、平均ステップ数、衝突合計、
失敗シード一覧を保存しています。失敗シードは除外しておらず、この実行ではすべての一覧が空でした。

この結果が対象とするのは、生成した有限個のエピソードです。他のシードや設定での成功を示すものでも、
ポリシー間を比較するものでもありません。SPL が 1 でも、連続的な走行経路が厳密な最短経路とは限りません。
参照経路は離散化したグリッド上の経路であり、オラクルはこれを平滑化し、ゴール半径内で停止します。

## 実行の再現 {#reproduce-the-run}

記録した評価は、以下に示すロックファイルで実行しました。レポートには評価時の
Git コミット、ソースの未コミット変更の有無、シード、ロックファイルのハッシュ、ランタイムのバージョンが含まれます。

```bash
pixi run --locked oracle-eval -- --seeds 20 --out out/research-summary-eval
```

現行版には pixi 0.85.0 以降が必要です。表のランタイムのバージョンは当時の測定環境の記録です。
コマンドは `out/research-summary-eval/report.json` を出力します。失敗エピソードの軌跡 PNG も保存しますが、
今回は生成されませんでした。以前の成果物が残らないよう、再実行には新しい出力ディレクトリを使ってください。
`tests/test_oracle.py` はレシピごとの失敗シードと衝突数の一致を検証し、平均 SPL は絶対誤差 0.001 まで許容します。

| 設定 | 使用値 |
|---|---|
| 環境 | `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.39`、pixi `default` 環境 |
| ランタイム | pixi 0.85.0; Python 3.12.13; NumPy 1.26.4; SciPy 1.17.1; Shapely 2.1.2; Gymnasium 1.3.0 |
| ロックファイル SHA-256 | `d682a0853593b3ed0b7d868fd6114b3dfbe0b58b62eae6b2a3e883414890d061` |
| エピソードの選択 | 登録された全 5 レシピ。シード 0–19 ごとに開始位置とゴールの組を 1 つ生成 |
| 環境ファクトリ | `runners.make_env(recipe, camera=False, lang=None)`。レンダリングなし、画像観測・指示観測なし |
| シミュレーション | `dt=0.05 s`、`frame_skip=4`（制御周期 0.2 s）、最大 1,000 制御ステップ。速度上限 1.0 m/s、2.0 rad/s |
| ワールド既定値 | ロボット半径 0.30 m。占有グリッド解像度 0.05 m（plaza のみ 0.10 m）。レシピは測定コミットの既定値 |
| オラクル | `runners.make_policy("astar", env=env)`。追加膨張余裕 0.15 m、先読み 0.5 m、追従最大速度 0.8 m/s、復帰 5 ステップ |

エントリポイントと集計は
[`scripts/run_oracle_eval.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/scripts/run_oracle_eval.py)
で定義しています。ファクトリは
[`runners.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/runners.py)、
既定値は
[`config.py`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/config.py)
と[レシピレジストリ・各モジュール](https://github.com/CyberAgentAILab/waymark-sim/tree/main/src/waymark_sim/gen/recipes)
にあります。
[A* オラクル実装](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/oracle/astar_oracle.py)
が平滑化、追従、復帰の動作を定めます。

## 指標の定義 {#metric-definitions}

ロボットとゴールの XY 距離がゴール半径以下（生成ゴールでは 0.5 m）になると成功です。
ループは成功または 1,000 ステップで終了します。明示的な停止行動や yaw の一致は要求しません。
この規則は
[`WaymarkEnv`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/env/waymark_env.py)
が実装しています。成功率は、レシピごとの全評価エピソード数に対する成功数です。

各エピソードの `L` を、リセット時の `shortest_path_length` とします。これはロボット半径に
0.05 m の余裕を加えて膨張させた占有グリッド上での、開始位置からゴールまでの A* 経路長です
（この実行では合計 0.35 m）。
[`OccupancyGrid`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/src/waymark_sim/maps/occupancy.py)
を参照してください。`P` は制御ステップごとの連続した真の姿勢間の XY 移動距離の合計です。
評価器は成功かつ `L` が正のとき `SPL = L / max(P, L)`、それ以外（参照長がない場合も含む）は
ゼロとします。平均 SPL は、失敗をゼロとして**全 20 エピソード**で平均した値です。
別のテスト閾値や参照経路に置き換えず、同梱する評価器の定義に従っています。
