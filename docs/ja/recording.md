<!-- translation-source: 1a4852bf2bf7a9916737e13514ba27163c6d4da7 -->
<!-- translation-source-sha256: a7875206135e5ef794fb9f9aca1d49f50b6b66e22d6e289979ff20cf23edfd26 -->
# 録画と結果共有 {#recording-and-sharing}

走行の様子は動画で、動作の数値は軌跡で確認できます。`capture-astar` は GIF/MP4、
`sim --record` は姿勢と速度行動の NPZ を出力します。どちらも評価レポートではありません。
指標と評価条件は[評価結果](results.md)を参照してください。

## A* の動画を録画する {#record-an-a-clip}

[default 環境](getting-started.md)を導入し、`PATH` 上で `ffmpeg` を使えるようにします。
viser ビューアーを開かない録画でも、動作する OpenGL が必要です。
任意アセットは必須ではありません。未取得なら手続き的な代替表現を使うため、
取得済みの環境とは見た目が変わる場合があります。

リポジトリのルートで、次の小さな例を実行します。

```bash
pixi run capture-astar -- --recipe supermarket --seed 0 --quality fast --width 480 --height 270 --gif-width 480 --stride 4 --max-steps 100 --tail 2 --out out/recording --stem supermarket-astar-seed0
```

`out/recording/supermarket-astar-seed0.mp4`（H.264）と
`out/recording/supermarket-astar-seed0.gif` を保存します。プレイヤーやブラウザーで開いて
走行を確認してください。映像はロボット、ゴール、計画経路、走行軌跡、指示文を載せた
斜め上からの俯瞰であり、ロボットの画像観測とは異なります。A* オラクルも姿勢・
ゴール・地図の真値という特権情報を使います。

revision `0486102ce238583ecf36df121ffe2423fd53ca24` では、74 ステップで成功し、末尾の静止分を含む22フレーム、
1.83秒の動画を出力しました。WSLg の pyglet バックエンド、`fast` 品質を使い、
任意アセットは未取得です。別の revision や環境では結果が変わる場合があります。
後述の Nav2 と OmniVLA の録画は、このガイドのためには再実行していません。

### レシピ・シード・保存先を変える {#change-the-recipe-seed-or-output}

`--recipe` を[登録済みのレシピ](recipes.md)に変え、`--seed` でエピソードを選びます。
同じ名前の GIF/MP4 は上書きされるため、結果ごとに `--stem` または `--out` を変えてください。
一時 PNG は `out/_demo_frames/<policy>/` 内で置き換えるので、同じ policy の録画は
同時に実行しないでください。`--out` を省略すると `docs/img/` に保存します。
実験結果は `out/` に置き、公開デモの上書きを避けてください。

| オプション | 効果 |
|---|---|
| `--quality fast` / `high` | 出力する俯瞰映像の品質。既定は `high`。画像条件付き policy 自身のカメラ設定は変更しない。 |
| `--width`、`--height`、`--fov` | 出力する俯瞰映像の大きさと水平視野角（度）。既定は1280、720、50。 |
| `--elev`、`--azim` | 俯瞰の仰角と方位角（度）。既定は52、32。 |
| `--stride` | N ステップごとに撮影し、初期姿勢と、成功または hold で終わった実行の最終姿勢も含める。既定は2。 |
| `--fps` | 再生時のフレーム毎秒。既定は12。stride と合わせて、シミュレーション時間に対する再生速度が変わる。 |
| `--gif-width` | GIF の横幅（ピクセル）。既定は720。MP4 は出力サイズを偶数に切り下げる。 |
| `--max-steps`、`--tail` | 最大ステップ数（既定800）で止め、末尾のフレームを追加で保持する枚数（既定8）。成功時や policy が自ら hold した時は早く終了する場合がある。 |

動画の長さや録画にかかった実時間は、policy の処理速度を示すものではありません。
シミュレーション・観測設定は[設定リファレンス](configuration.md)、ループの計時は
[プロファイリング](development/tasks.md#profiling)を参照してください。

### 別の対応 policy を選ぶ {#select-another-supported-policy}

既存タスクが policy と必要な pixi 環境を選びます。

| Policy | タスク | 追加要件 |
|---|---|---|
| `astar` | `pixi run capture-astar` | default 環境、OpenGL、ffmpeg。 |
| `omnivla` | `pixi run -e omnivla capture-omnivla` | GPU、checkpoint、[OmniVLA のセットアップ](policies.md#omnivla-deep-dive)。goal modality も確認する。 |
| `nav2-closed` | `pixi run -e full capture-nav2` | full 環境と動作する ROS/Nav2。タスク自身が Nav2 スタックを起動する。 |
| `vlm` | `pixi run -e vlm capture-vlm` | vlm 環境。実 API で走行する場合は `configs/env/openai.env` が必要。タスクは OpenAI backend を使い、1 指示につき最大 40 回送信する。[記録済みの応答の再生](#record-and-replay-vlm-replies)も可能。ゴール到達時は `SUCCESS`、`arrived` やリクエスト上限で終わった場合は `stopped at … m` と表示する。 |

## VLM 応答を記録・再生する {#record-and-replay-vlm-replies}

`sim-vlm` または `capture-vlm` に `--vlm-record FILE` を渡すと、実 API の応答を記録できます。
既存のディレクトリ内に新規ファイルを指定してください。`--vlm-replay FILE` は記録した応答を順番に返すため、
API キー、SDK、エンドポイントなしで実行できます。再生を動画にする場合は OpenGL と ffmpeg が必要です。

```bash
mkdir -p out/recording
pixi run -e vlm sim-vlm -- --headless --vlm-backend openai --recipe supermarket --seed 1 --max-steps 800 --vlm-record out/recording/vlm-seed1.jsonl
pixi run sim -- --policy vlm --headless --recipe supermarket --seed 1 --max-steps 800 --vlm-replay out/recording/vlm-seed1.jsonl
pixi run -e vlm capture-vlm -- --recipe supermarket --seed 1 --vlm-replay out/recording/vlm-seed1.jsonl --out out/recording
```

記録時と同じレシピ、シード、シミュレーション設定を使います。ビューアーでの走行を再現するときは、
同じ指示と操作を同じシミュレーションステップで行います。JSONL には VLM 呼び出しごとに、構造化応答の全文、
トークン使用量、再送を含む送信回数、または VLM エラーを 1 行で記録します。
再生中も制御ループは通常どおり経路計画と追従制御を行います。記録を使い切ったあとに VLM へ問い合わせると、
通常の VLM エラーとして処理します。

同じレシピ・シード・保存先のオプションを `--` の後に付けます。
全オプションはタスクの `--help` で確認できます。元のスクリプトは ROS 対応環境で
`--policy nav2-plan` も受け付けます。新しい Python policy は[policy 契約](policies.md)に
沿った組み込みが必要で、任意の名前を CLI に渡して選べるわけではありません。
指示文が字幕にあるだけでは、その policy が言語を使った証拠にはなりません。
公開済みの OmniVLA デモは pose goal を使っています。

### WSLg の表示設定 {#wslg-display-setup}

EGL が描画デバイスを開けない場合は、既存の pyglet バックエンドで WSLg の X11 表示を
使えます。次はこのマシンで検証した経路です。WSLg と X11 のロケールデータが必要で、
OpenGL を不要にする方法ではありません。

```bash
pixi shell
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
export WAYMARK_GL=pyglet
export XLOCALEDIR=/usr/share/X11/locale
python scripts/capture_demo.py --policy astar --recipe supermarket --seed 0 --quality fast --width 480 --height 270 --gif-width 480 --stride 4 --max-steps 100 --tail 2 --out out/recording --stem supermarket-astar-seed0
exit
```

他のシステムの要件は[描画環境の注意点](getting-started.md#quirks)を参照してください。

## 数値の軌跡を保存する {#save-a-numeric-trajectory}

A* オラクルではビューアーとカメラを両方無効にすれば、OpenGL なしで次の記録を実行できます。
先に保存先の親ディレクトリを作ります。

```bash
mkdir -p out/recording
pixi run sim -- --recipe supermarket --seed 0 --policy astar --headless --no-camera --quality fast --max-steps 100 --speed 100 --record out/recording/supermarket-astar-seed0.npz
```

100ステップ分のステップ後の姿勢と速度行動を保存します。この runner は `--max-steps` で
実行を制限し、ゴール到達後も続きます。`--headless` はビューアーだけを無効にします。
画像を必要とする policy に `--no-camera` は適しません。

圧縮 NumPy アーカイブには `poses`（真値の x/y/yaw、m・rad）と `actions`
（v/omega、m/s・rad/s）があります。この A* 例の shape は `(100, 3)` と `(100, 2)` です。
ウェイポイント辞書は `actions` に保存しないため、別の policy では姿勢と行動の行数が
一致するとは限りません。画像・時刻・報酬・終了フラグ・設定は含みません。
単独で再実行できる形式ではなく、軌跡を再生する CLI もありません。

## 共有に必要な情報 {#share-enough-context}

出力と実行したコマンドに加えて、次を添えてください。

- コード revision（`git rev-parse HEAD`）と未コミットのレシピ・コード変更。
- レシピ、seed、レシピ設定または編集したワールドドキュメント、変更したシミュレーション・観測・描画設定。既定値を使った場合も明記する。
- Policy、goal modality、必要なら checkpoint revision と ROS 設定。
- OS、pixi 環境、GL バックエンド／ドライバー、出力サイズ、quality、stride、fps。
- 任意アセット・テクスチャの取得状態、ログ、成功・失敗と期待した結果。

設定やワールドの成果物を出力と一緒に保管してください。MP4/GIF や NPZ 単独では
設定を保存しません。seed だけでは、revision・アセット・policy 実行をまたぐ再現性を
保証しません。不具合報告では最小の再現コマンドを添え、録画の失敗とナビゲーションの
失敗を区別してください。既存の例は[policy のデモ](policies.md#demos)で確認できます。
