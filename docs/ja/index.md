<!-- translation-source: bf3776f35b7d2caaf10172746b3720d86faacd70 -->
<!-- translation-source-sha256: fbdc6507f92dc50d25a42c86e104f714a0d48baf537419caca07f2955570cab4 -->
# waymark-sim

Vision-Language Navigation（VLN）研究のための、決定的に生成できる 2.5D シミュレータです。

## 目的から始める {#choose-a-starting-point}

- **[まず動かす](quick-start.md)。** pixi の `default` 環境でワールドを生成し、ブラウザーで
  ロボットの走行を表示して、少数エピソードの A* 評価を試します。
- **ワールドを作る。** Claude Code を使って[レシピの要件を伝える](world-interview.md#start-an-interview)か、
  ブラウザーで[固定レイアウトを編集](world-document.md#usage)します。
  下の[生成環境の実例](#generated-environments)も参照してください。
- **[自分のポリシーを接続する](policies.md)。** 共通のポリシー契約を確認し、
  [Env API](env-api.md)で観測の選択と行動の入力方法を調べます。
- **[ナビゲーションを評価する](quick-start.md#4-evaluate-three-episodes)。**
  A* オラクルの動作確認を実行し、[評価結果](results.md)で指標、記録済みの結果、再現条件を確認します。

プロジェクト自身の利用例と研究の参照先は、[利用例と研究](showcase.md)にまとめています。

<figure class="hero-demo" markdown>
  <video autoplay loop muted playsinline controls width="1280" height="720">
    <source src="../img/demo_astar.mp4" type="video/mp4">
    <img src="../img/demo_astar.gif" alt="スーパーマーケットを移動する A* オラクル">
  </video>
  <figcaption>真値の地図とゴール位置を使ってスーパーマーケットを走る A* オラクル。
    動画にはロボット（青）、計画経路（オレンジ）、実際にたどった経路（青緑）が表示されます。
    <a href="policies.md#demos">ほかのポリシーのデモを見る</a></figcaption>
</figure>

**プロジェクト著者** — Kohei Honda（名古屋大学・CyberAgent AI Lab）、
Masafumi Endo、Yasuhiro Yoshimura（CyberAgent AI Lab）。

本プロジェクトは CyberAgent AI Lab で実施しました。

**論文著者** — Masafumi Endo（株式会社サイバーエージェント）、
Kohei Honda（株式会社サイバーエージェント・名古屋大学）、Ryo Yonetani（株式会社サイバーエージェント）。
[Commonsense-Grounded Path Planning from Abstract Instructions（arXiv）](https://arxiv.org/abs/2609.22813)

著者が異なるのは、シミュレータの開発と、それを用いた経路計画研究への貢献をそれぞれ記載しているためです。

- **環境とタスクをまとめて生成。** 同梱のレシピや自作のレシピから、ナビゲーション実験に使う
  2.5D レイアウト、物体、ゴール、言語指示を生成できます。
- **1 つの空間モデルを共有。** 同じ 2D フットプリントから、衝突判定、LiDAR、地図、
  レンダリングの用途に応じた形状を導出します。
- **共通インターフェースでポリシーを接続。** 自分のポリシーや、同梱の A* オラクル、
  ROS 2 / Nav2、OmniVLA との連携を同じ制御ループで利用できます。

## 概要 {#overview}

### 要旨 {#abstract}

waymark-sim は、Vision-Language Navigation（VLN）ポリシーを評価する手続き生成型の 2.5D 環境です。
スーパーマーケット、モール、広場、病院、レストランの 5 つのレシピを同梱しています。
独自のレシピで新しい 2.5D 環境を定義し、空間的なゴールと言語指示を含む
ナビゲーションエピソードを生成できます。Gymnasium 環境が観測と行動を共通の
ポリシーインターフェースに接続し、真値を使う A* オラクル、ROS 2 / Nav2、OmniVLA を利用できます。
{ .lead }

### 方法 {#method}

ワールドモデルは、高さと意味情報を持つ **2D フットプリント**を保持します。衝突判定、LiDAR、
占有グリッド、フロアマップ、レンダリングは、このモデルから各表現を導出します。
形状は用途に応じて使い分け、可視性と衝突のフラグで対象エンティティを選びます。
表示専用の看板や装飾は障害物になりません。区別の詳細は[アーキテクチャ](architecture.md)を参照してください。

同じコードと依存関係のもとでは、レシピ・設定・シードの組み合わせからレイアウト、
物体、開始位置、ゴール、指示が決まります。描画結果も比較する場合は、関連アセットと
描画設定、実行環境を揃えてください。

同期的な `policy(obs, info) -> action` ループが、ポリシーの計算時間に依存しない一定の制御周期で
シミュレーションを進めます。[Env API](env-api.md)では観測、行動、エピソード終了を、
[ポリシー](policies.md)では共通インターフェースと各実装を説明しています。

### 結果 {#result}

真値にアクセスする A* オラクルは、2026-12-09 の評価で各レシピのシード 0–19 を使い、
**100/100 エピソード**でゴールに到達しました。これは真値地図を使った経路計画と閉ループ制御の測定であり、
画像や言語の理解を評価するものではありません。

| レシピ | 成功数 / エピソード数 | 成功率 | 平均 SPL |
|---|---:|---:|---:|
| Hospital | 20 / 20 | 100% | 1.0000 |
| Mall | 20 / 20 | 100% | 1.0000 |
| Plaza | 20 / 20 | 100% | 0.9960 |
| Restaurant | 20 / 20 | 100% | 1.0000 |
| Supermarket | 20 / 20 | 100% | 1.0000 |

平均 SPL は失敗をゼロとして全エピソードを含みます。この実行では失敗も衝突も観測されませんでした。
保存したレポート、厳密な指標、設定、再現コマンドは[評価結果](results.md)を参照してください。
この小規模なオラクル評価は、学習済みポリシーの性能や実世界への転移を示すものではありません。
[Nav2、OmniVLA、VLM のデモ](policies.md#demos)は別の例であり、この定量評価には含みません。

### 生成環境の実例 {#generated-environments}

同じ条件のフロアマップ・ロボット視点・生成された指示文・再現コマンドを、
[レシピの実例](recipes.md)で比較できます。

<figure>
  <img src="../img/floormaps.png" alt="スーパーマーケット、モール、広場、病院、レストランの生成フロアマップ">
  <figcaption>シードから決定的に生成したフロアマップ。左からスーパーマーケット、モール、広場、病院、レストラン。</figcaption>
</figure>

### 5 つの環境と 5 系統のポリシー {#five-environments-five-policy-families}

インストールはすべて [pixi](getting-started.md) が管理します。5 つの pixi 環境が交換可能な
ポリシーに対応します。どのポリシーも同じ `policy(obs, info) -> action` 契約を満たすため、
同じループで利用できます。

| pixi 環境 | features | ポリシー系統 | 追加されるもの |
|---|---|---|---|
| `default` | render · viz · dev | **A\* オラクル** | sim core + カメラ + viser。torch、ROS は不要 |
| `ros` | ros · dev | **Nav2**（単独） | bridge/nav2/rviz タスク用の ROS 2 Jazzy + Nav2 + RViz |
| `omnivla` | render · viz · omnivla · dev | **OmniVLA** | PyTorch 2.6 + OpenVLA-OFT transformers fork |
| `vlm` | render · viz · vlm · dev | **VLM ナビゲーション** | API の背後にある VLM を呼ぶ `openai` クライアント |
| `full` | render · viz · omnivla · vlm · ros · dev | **すべて** | viser + render + torch + ROS 2 を 1 プロセスで実行（numpy 2.x） |

!!! note
    **sim core はインポート時に torch、ROS、GL を必要としない**設計です。default 環境は PyTorch を
    導入しません。`rclpy` は Nav2 ポリシーでのみ、torch は OmniVLA でのみ読み込まれます。
    これにより基本環境のインストールを小さく、高速に保っています。

## ライセンス {#license}

waymark-sim のソースコードは Apache License 2.0（Apache-2.0）で公開しています。
ライセンスの全文は [LICENSE](https://github.com/CyberAgentAILab/waymark-sim/blob/main/LICENSE)、
同梱する第三者コードのライセンスと著作権表示は [NOTICE](https://github.com/CyberAgentAILab/waymark-sim/blob/main/NOTICE) を参照してください。

ダウンロードする依存関係とアセットのライセンスは、README の
[第三者ソフトウェアとアセット](https://github.com/CyberAgentAILab/waymark-sim#third-party-software-and-assets) に記載しています。
