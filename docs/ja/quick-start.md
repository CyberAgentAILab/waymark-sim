<!-- translation-source: 85732e48682ee6a030c958413fa24c2ca2fb5260 -->
<!-- translation-source-sha256: 0bbb7f8f22f4990e0aecbbb6ab6b0da2edb92244794923140124c5b7165ebd49 -->
# クイックスタート

スーパーマーケットを生成し、ブラウザーで A* オラクルの走行を見てから、少数の
エピソードを閉ループ評価します。すべて既定の pixi 環境で実行でき、ROS、
モデルのチェックポイント、任意アセットのダウンロードは不要です。

## 1. インストールしてリポジトリを開く {#1-install-and-open-the-repository}

先に [pixi](https://pixi.sh/latest/installation/) 0.85.0 以降と Git をインストールしてください。
既定環境は **Linux x86_64** と **macOS Apple Silicon** に対応しています。
Windows では WSL2 上の Linux を利用できます。ブラウザーにカメラ映像を表示するには、オフスクリーン
OpenGL が必要です。Linux ではホストの EGL ドライバーを使います。macOS には
ソフトウェア OSMesa が含まれますが、低速になる場合があります。ドライバーと
macOS のネイティブ GL については[描画とシステム固有の注意点](getting-started.md#quirks)を
参照してください。以下のワールド生成と評価には GL は不要です。

GPU のない Ubuntu または Debian で 3D 描画を使う場合は、Mesa のソフトウェア
EGL ドライバーをインストールしてください。

```bash
sudo apt install libegl1 libegl-mesa0
```

```bash
git clone https://github.com/CyberAgentAILab/waymark-sim.git
cd waymark-sim
pixi install --locked
```

以降はすべて、このリポジトリルートを作業ディレクトリにします。
インストールするとローカルに `.pixi/` 環境が作られます。同梱の手続き生成による
形状とテクスチャは `fetch-assets` や `fetch-textures` なしで利用できます。
任意の追加環境は[セットアップと環境](getting-started.md)を参照してください。

## 2. ワールドを1つ生成する {#2-generate-one-world}

```bash
pixi run gen-world -- --recipe supermarket --seed 0 --out out/quick-start/worlds
```

コマンドは成果物のディレクトリと、生成した英語・日本語の指示文を表示します。
`out/quick-start/worlds/<world_id>/` の `floor_map.png` を開いて配置を確認します。
同じディレクトリにワールドの YAML/JSON、占有マップ、ナビゲーショングラフも
保存されます。`<world_id>` は表示された実際の名前であり、そのまま入力する
ディレクトリ名ではありません。

## 3. ロボットの走行を見る {#3-watch-the-robot}

```bash
pixi run sim -- --recipe supermarket --seed 0 --policy astar --quality fast --autopilot
```

コマンドを起動したまま、ブラウザーで **<http://localhost:8080>** を開きます。
ロボットが生成されたゴールへ向けて走り始めます。シーンにはゴール、計画経路、
ロボットが表示され、前方カメラの小窓でロボットの視点を確認できます。
`fast` は影、スーパーサンプリング、窓や柱などの装飾を省き、OpenGL の描画負荷を減らします。

空いている床をクリックすると別のゴールを設定でき、**Control → stop** で
ポリシーを停止できます。終了時はターミナルで **Ctrl+C** を押します。
操作や他のポリシーは[対話操作](interactive-play.md)を参照してください。
リモートホストではポート8080を転送し、手元のブラウザーで開いてください。

OpenGL を使えない場合は、ビューアーとカメラ描画を無効にして A* で 100 ステップ走行し、
評価へ進みます。

```bash
pixi run sim -- --headless --no-camera --autopilot --max-steps 100
```

## 4. 3エピソードを評価する {#4-evaluate-three-episodes}

```bash
pixi run oracle-eval -- --recipes supermarket --seeds 3 --out out/quick-start/eval --save-all
```

ビューアーやカメラ描画なしで seed **0・1・2** を実行します。各エピソードの状態、
ステップ数、経路長で重み付けした成功指標（SPL）、衝突数に続き、集計結果を表示します。
`out/quick-start/eval/report.json` の `success_rate`、`mean_spl`、
`total_collisions`、`failed_seeds` を確認してください。`--save-all` を指定すると、
軌跡の PNG が `out/quick-start/eval/supermarket/seed0000.png` から
`seed0002.png` まで保存されます。再実行には新しい出力ディレクトリを使い、
古いファイルを今回の結果と取り違えないようにしてください。

A* オラクルは**正解の姿勢・ゴール・占有グリッド**を受け取ります。
これは地図に基づく計画と閉ループ制御の確認であり、画像認識や言語理解の評価では
ありません。3エピソードの成功は動作確認であり、ベンチマーク結果ではありません。
指標の定義、より多くのエピソードでの記録、正確な再現条件は
[評価結果](results.md)を参照してください。

再現可能な比較にはコードのリビジョン（`git rev-parse HEAD`）、`pixi.lock`、
レシピ、設定、seed を記録します。描画の比較にはアセットのマニフェストと
ダウンロード済みファイル、描画環境も必要です。seed だけではバージョンを越えて
同じ結果になるとは限りません。

## 次のステップ {#next-steps}

- [ワールドドキュメント](world-document.md)：固定配置のエクスポートと編集。
  [ブラウザーエディター](env-api.md#world-editor)も利用できます。
- [Env API](env-api.md)：観測の選択と Python からの環境操作。
- [ポリシー](policies.md)：ポリシーの接続、Nav2 と OmniVLA のセットアップ。
- [セットアップと環境](getting-started.md)：任意アセット、追加環境、プラットフォーム固有の問題への対処。
