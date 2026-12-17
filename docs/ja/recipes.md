<!-- translation-source: e9a353bf8687a52c51e3c36babfc1afdf3072e03 -->
<!-- translation-source-sha256: 71af81c01a88513d56db888f577828ce6fa82beb9e5ea35474367490a37104cb -->
# レシピの実例

同じ条件の平面図・ロボット視点・実際に生成された指示文から、同梱の5レシピを選べます。
下の各ペアはレシピの既定設定と **各節に記載する seed** を使っています。前方カメラは初期ロボット姿勢からの画像であり、
目的地が写っているとは限りません。平面図にはレイアウトや目的地の情報が含まれるため、
ロボットの画像観測とは異なります。[基本概念](concepts.md)も参照してください。

## 実例を再現する {#reproduce-an-example}

`default` 環境で前方画像を生成するには動作する OpenGL が必要です。平面図だけの生成には不要です。
この実例では任意の GLB アセットや写真テクスチャをダウンロードせず、手続き的な形状とテクスチャへの
フォールバックを使っています。画像の品質は `fast`、前方カメラは 480 × 360 のピンホール、水平視野角は100°、
それ以外は `RenderConfig` の既定値です。平面図は 0.05 m/pixel、英語ラベル、出発点・目的地のマーカーを使います。

```bash
pixi run recipe-examples -- --recipe supermarket --seed 0 --quality fast --out out/recipe-examples
```

`supermarket` と `0` を下の各節のレシピ名と seed に置き換えてください。コマンドは
`<out>/<recipe>/floor.png`、`front.png`、`example.json` を出力します。JSON には指示文、seed、
world ID、描画設定が記録されます。掲載する指示文はその記録から引用したもので、新たに書いた例文ではありません。
シリアライズしたワールド、占有地図、ナビゲーショングラフも必要な場合は、
[クイックスタート](quick-start.md#2-generate-one-world)の `pixi run gen-world` を使ってください。

### WSLg での再現 {#wslg-reproduction}

これらの画像は、WSL2・WSLg・NVIDIA RTX 4060 Laptop GPU・Mesa 25.2.8 の D3D12 経路で、
既存の pyglet バックエンドを使って生成しました。この環境では EGL が描画デバイスを開けませんでした。
下の設定では X11 経由で描画できました。WSLg のディスプレイと X11 のロケールデータが利用できる場合に使ってください。

```bash
pixi shell
unset WAYLAND_DISPLAY
export XDG_SESSION_TYPE=x11
export WAYMARK_GL=pyglet
export XLOCALEDIR=/usr/share/X11/locale
python scripts/recipe_examples.py --recipe supermarket --seed 0 --quality fast --out out/recipe-examples
exit
```

変数は `pixi shell` の中で設定してください。`clean-env` タスクは継承した変数を除去します。
これは確認済みの WSLg 経路であり、画面なしの Linux や他の WSL 環境での動作を保証しません。
この実例集では、ハードウェア EGL・OSMesa・macOS での動作は確認していません。

実例は `e9a353b` のシミュレータコードと、リポジトリの lock 済み依存を使って生成しました。
特定の結果を再現するには、コード・設定・依存・アセット・描画環境も固定してください。
seed だけではバージョンを越えた画素の一致を保証しません。品質プリセットは[レンダリング](rendering.md)を参照してください。

## Supermarket

平行に並ぶ棚と商品エリアがあります。通路の走行や、物体との位置関係を使う指示を試す用途に向きます。

- レシピ: `supermarket`、seed: `0`、ワールド: `supermarket-000000-45cb22b9`。
- 指示文: 「青果の棚のそばの冷凍食品の棚まで行ってください。」

<div class="demo-grid">
  <figure>
    <img src="../img/recipes/supermarket/floor.png" alt="seed 0 の supermarket の平面図。出発点と目的地のマーカー付き">
    <figcaption>seed 0 の平面図。</figcaption>
  </figure>
  <figure>
    <img src="../img/recipes/supermarket/front.png" alt="seed 0 の supermarket の初期ロボット姿勢からの前方カメラ画像">
    <figcaption>初期姿勢からの前方カメラ、fast 品質。</figcaption>
  </figure>
</div>

## Mall

店舗入口が並ぶショッピング通路です。店名で指定された目的地への走行を試せます。

- レシピ: `mall`、seed: `0`、ワールド: `mall-000000-1cf0f877`。
- 指示文: 「衣料品店に向かってください。」

<div class="demo-grid">
  <figure>
    <img src="../img/recipes/mall/floor.png" alt="seed 0 の mall の平面図。出発点と目的地のマーカー付き">
    <figcaption>seed 0 の平面図。</figcaption>
  </figure>
  <figure>
    <img src="../img/recipes/mall/front.png" alt="seed 0 の mall の初期ロボット姿勢からの前方カメラ画像">
    <figcaption>初期姿勢からの前方カメラ、fast 品質。</figcaption>
  </figure>
</div>

## Plaza

建物や屋外の設備がある広場です。開けた空間の移動や、建物を目的地にした走行を試せます。

- レシピ: `plaza`、seed: `0`、ワールド: `plaza-000000-d2138cd1`。
- 指示文: 「交番に向かってください。」

<div class="demo-grid">
  <figure>
    <img src="../img/recipes/plaza/floor.png" alt="seed 0 の plaza の平面図。出発点と目的地のマーカー付き">
    <figcaption>seed 0 の平面図。</figcaption>
  </figure>
  <figure>
    <img src="../img/recipes/plaza/front.png" alt="seed 0 の plaza の初期ロボット姿勢からの前方カメラ画像">
    <figcaption>初期姿勢からの前方カメラ、fast 品質。</figcaption>
  </figure>
</div>

## Hospital

廊下に診療科の部屋が並びます。部屋や診療科を目的地にした走行を試せます。

- レシピ: `hospital`、seed: `1`、ワールド: `hospital-000001-eaccf5e0`。
- 指示文: 「緑の自販機まで行ってください。」

<div class="demo-grid">
  <figure>
    <img src="../img/recipes/hospital/floor.png" alt="seed 1 の hospital の平面図。出発点と目的地のマーカー付き">
    <figcaption>seed 1 の平面図。</figcaption>
  </figure>
  <figure>
    <img src="../img/recipes/hospital/front.png" alt="seed 1 の hospital の初期ロボット姿勢からの前方カメラ画像">
    <figcaption>初期姿勢からの前方カメラ、fast 品質。</figcaption>
  </figure>
</div>

## Restaurant

オープンキッチンの前にテーブルと椅子が並びます。客席の間の経路やカウンターを目的地にした走行を試せます。

- レシピ: `restaurant`、seed: `1`、ワールド: `restaurant-000001-02c8957a`。
- 指示文: 「テーブル席の近くの通路側の4人席まで移動してください。」

<div class="demo-grid">
  <figure>
    <img src="../img/recipes/restaurant/floor.png" alt="seed 1 の restaurant の平面図。出発点と目的地のマーカー付き">
    <figcaption>seed 1 の平面図。</figcaption>
  </figure>
  <figure>
    <img src="../img/recipes/restaurant/front.png" alt="seed 1 の restaurant の初期ロボット姿勢からの前方カメラ画像">
    <figcaption>初期姿勢からの前方カメラ、fast 品質。</figcaption>
  </figure>
</div>
