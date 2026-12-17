<!-- translation-source: 4a400d9cb239f88aca3a1d0aa3608458ba059628 -->
<!-- translation-source-sha256: 1527b6abaa1846e6a096046606cb80e57cac8239bbed4d0acd39926f81f0d41e -->
# セットアップと環境 {#setup-environments}

最初の実行は[クイックスタート](quick-start.md)を参照してください。
このページでは環境の選択、任意のダウンロード、プラットフォーム固有の詳細を説明します。

ROS 2 Jazzy（RoboStack 経由）を含め、すべてプロジェクト内の [pixi](https://pixi.sh)（0.85.0 以降）環境に
インストールします。`pyproject.toml` は実行時依存を宣言せず、Python パッケージはすべて pixi で管理します。
Python は `3.12` に固定しています。

## 5 つの環境 {#the-five-environments}

```bash
pixi install              # default: sim core + render + viser
pixi install -e ros       # ROS 2 Jazzy + Nav2 + RViz (optional)
pixi install -e omnivla   # + PyTorch 2.6 / OmniVLA        (optional, needs a GPU)
pixi install -e vlm       # + openai client / VLM navigation (optional, needs an endpoint)
pixi install -e full      # everything in one env: viser + render + torch + ROS 2
```

6 つ目の `docs` 環境には、このサイトのビルド用の [Zensical](https://zensical.org/) だけを入れています
（`pixi run docs-serve` / `docs-build`）。default feature を含まないため、シミュレータの依存は導入しません。

!!! warning
    ros/full 環境と同じシェルで `source /opt/ros/…` を実行しないでください。
    Python のシミュレーション・テスト・docs タスクは `clean-env` で動作し、システムの ROS から
    `PYTHONPATH` / `AMENT_PREFIX_PATH` / `LD_LIBRARY_PATH` が漏れ込むのを防ぎます。
    `rviz` は画面用の変数を保持し、ROS のパスを明示的に初期化します。
    `docs-only-change` はホストの Bash と Git を使います。

## OmniVLA のセットアップ {#omnivla}

[OmniVLA](https://github.com/NHirose/OmniVLA) は 7B OpenVLA-OFT モデルです。
git サブモジュールを変更せずに使います。pip インストールはしません
（[ポリシー](policies.md)参照）。新しくクローンした状態から次を実行します。

```bash
git submodule update --init            # third_party/OmniVLA (code)
pixi install -e omnivla                # torch 2.6.0 + moojink transformers fork
pixi run -e omnivla omnivla-download   # -> checkpoints/omnivla-original (~16 GB, resumable)
pixi run -e omnivla omnivla-smoke      # one forward pass — verifies the install
```

| 要件 | 詳細 |
|---|---|
| GPU | CUDA 12、VRAM 20 GB 以上（bf16、ピーク約 15 GiB）。EGL レンダラと GPU を共有します。 |
| サブモジュール | `third_party/OmniVLA` は**必須**です。存在しない場合、ローダは `git submodule update --init` を案内する `FileNotFoundError` を送出します。 |
| チェックポイント | `NHirose/omnivla-original` → `checkpoints/omnivla-original`（git 管理外）。解決順は明示引数 &gt; `WAYMARK_OMNIVLA_CHECKPOINT` &gt; 既定パスです。 |

既定のダウンロードは `NHirose/omnivla-original` のコミット
[`e36a84d4923c041149d441f93f3bdb7092bb5f07`](https://huggingface.co/NHirose/omnivla-original/tree/e36a84d4923c041149d441f93f3bdb7092bb5f07)
に固定しています。コマンドはダウンロード前に選択したリポジトリとリビジョンを表示します。
`--revision`（Hugging Face のブランチ、タグ、コミット）で変更できます。ブランチとタグは移動しうるため、
再現可能な実験には完全なコミット SHA を指定してください。別の `--repo` には明示的な `--revision` が必要です。

再現可能なダウンロードには**空の出力ディレクトリ**を使ってください。既存のチェックポイントディレクトリは
自動削除しません。そこへ再開すると、選択したリビジョンにない古いファイルが残る場合があります。
新しい出力先を使う例です。

```bash
pixi run -e omnivla omnivla-download --revision e36a84d4923c041149d441f93f3bdb7092bb5f07 --out checkpoints/omnivla-e36a84d
```

推論時は既存の `--checkpoint` オプションまたは `WAYMARK_OMNIVLA_CHECKPOINT` でそのディレクトリを選びます。
別のモデルリポジトリでは、`--repo OWNER/MODEL` と `--revision FULL_COMMIT_SHA`、および別の空の
`--out` ディレクトリを指定します。リポジトリ名とコミットは実際の値に置き換えてください。
別のリポジトリをダウンロードできても、OmniVLA ローダとの互換性を保証するものではありません。

### 推論の依存関係を固定する理由 {#why-the-inference-dependencies-are-pinned}

`omnivla` と `full` 環境は推論の依存関係だけをインストールし、サブモジュールを学習スタックごと
pip インストールすることはありません。上流の基準は
[サブモジュールのコミットにおける OmniVLA の依存宣言][omnivla-deps]です。
上流の transformers URL はリビジョンを指定していませんが、このプロジェクトでは再現性のため
[OpenVLA-OFT fork をコミット `bc339d9`][transformers-deps] に固定しています。

| 採用値 | 維持する理由 | 更新前の確認 |
|---|---|---|
| `torch==2.6.0`, `torchvision==0.21.0` | この組み合わせは `omnivla` と ROS 統合用の `full` の両方で依存関係を解決できます。PyTorch 2.6 では [CVE-2025-32434](https://github.com/pytorch/pytorch/security/advisories/GHSA-53q9-r3pm-6pq6) が修正されています。 | 両環境の依存関係を解決し、それぞれ NumPy との相互運用、チェックポイント読み込み、GPU 推論を確認します。 |
| transformers fork at `bc339d9ad707454c0c115970db43c260067c61ab` | 上流は行動トークン間の双方向注意と並列デコードのためにこの fork を明示的に要求します。代替が同じ動作を満たすまで選択コミットを維持します。 | processor/model 読み込み、行動デコード、閉ループ動作を確認します。通常の transformers リリースでも同じ確認が必要です。 |
| `tokenizers==0.19.1` | OmniVLA の固定値と一致します。採用 fork は `>=0.19,<0.20` を許容し、`0.19.1` 自体を必須とはしていません。プロジェクトの固定値の緩和は未検証です。 | プロンプトのトークン化、行動トークン ID、チェックポイント processor 読み込み、GPU 推論を確認します。 |
| `timm==0.9.10` | 視覚スタックの OmniVLA 固定値と一致します。より限定的な互換性上の理由は確認しておらず、緩和は未検証です。 | 視覚バックボーン読み込み、画像前処理、GPU 推論を確認します。 |

推論関連の更新では、更新前後で同じチェックポイントと評価設定を使い、
`pixi run -e omnivla omnivla-smoke`、`pixi run -e omnivla test-omnivla`、
`pixi run -e omnivla omnivla-eval` を実行してください。`-e full` でも繰り返し、ROS 統合環境を確認します。
コマンド完了だけでなく、デコードされた行動と成功率 / SPL を比較してください。

上に記載した固定リビジョンのチェックポイントを使ってください。
ローダはプロジェクタとアクションヘッドの状態辞書の読み込みに `weights_only=True` を指定します。
チェックポイントには Llama 2 由来の重みが含まれます。
再配布する場合は第 1(b) 項に従い、Llama 2 のライセンス契約書を添付し、Notice ファイルに帰属表示を記載してください。
ダウンロード、利用、再配布の前に [Llama 2 Community License](https://ai.meta.com/llama/license/) と
Acceptable Use Policy を確認してください。

[omnivla-deps]: https://github.com/NHirose/OmniVLA/blob/5182600cb4a9ee07684e17cdd2a6cbafc56b8a68/pyproject.toml
[transformers-deps]: https://github.com/moojink/transformers-openvla-oft/blob/bc339d9ad707454c0c115970db43c260067c61ab/setup.py

## 写真テクスチャ（任意） {#photo-textures-optional}

[ambientCG](https://ambientcg.com) の CC0 PBR マップセット（約 116 MB、14 スロットの 28 バリアント）で、
床、壁、柱、通路、店舗正面・建物外装、キオスク、案内板、販促用かご、噴水、天井の手続き生成表面を置き換えます。
床は画面を大きく占め、0.4 m の近距離から見えるため 2K、それ以外は 1K です。
`fast` では 512 px に縮小します。

```bash
pixi run fetch-textures   # -> src/waymark_sim/assets/textures/ (git-ignored JPGs)
pixi run fetch-all        # meshes + textures in one go
```

バリアントごとの zip には色、法線、オクルージョン、粗さ、変位が含まれ、1 回で全マップを取得できます。
生のバイト列をそのまま保存するため、`assets/textures/manifest.yaml` の固定 `sha256` をどこでも再現できます。
不一致の場合はタスクが失敗し、既存ファイルを保持します。取得元の変更を確認して再固定する場合は
`--force --update-hashes` を指定してください。未取得でも各表面は手続き生成にフォールバックするため、
クローン直後やテストではネットワークは不要です。

## メッシュアセット（任意） {#mesh-assets-optional}

Poly Haven の CC0 フォトスキャンメッシュで、植物、植木鉢、樹木、彫像、ベンチ、街灯、床の小物の
手続き生成モデルを置き換えます。スーパーマーケット什器は[パラメトリックに構築](rendering.md#photorealism)します。

既定で取得するソースファイルは約 59 MB です。任意の `tree` カテゴリには、949 MB のマツと
208 MB のジャカランダのメッシュなど、追加で約 1.29 GB が必要です。マツ 1 本の簡略化に
20 分以上かかり、プロセスが約 8 GB のメモリを使用した実績があります。樹木を取得する場合は、
8 GB を超える空きメモリがあるホストで実行してください。

新しいエントリは `pixi run polyhaven-entry --slug <slug> --category <category>` で作成します。
Poly Haven API から貼り付け可能なマニフェストブロックを表示します。生成される兄弟 `.bin` と
テクスチャの URL は手入力で間違えやすく、誤りがあると手続き生成角柱へ静かにフォールバックします。
貼り付け前にモデルを開いてください。ダウンロードに同じ物体の複数コピーが含まれる場合は `--single-instance` を指定します。

```bash
pixi run fetch-assets   # -> src/waymark_sim/assets/meshes/ (git-ignored GLBs)
pixi run fetch-assets -- --only tree   # optional large scans
```

変換前に取得したソースの SHA-256 を照合します。不一致の場合はタスクが失敗し、既存の GLB を保持します。
取得元の変更を確認した場合に限り、`--force --update-hashes` を指定してください。

未取得でもエンティティはパラメトリックな什器や手続き生成テクスチャへフォールバックします。
カタログは `src/waymark_sim/assets/meshes/manifest.yaml` にあります。管理対象はマニフェストのみで、GLB は取得します。
衝突、LiDAR、ナビゲーションは**常に** 2D フットプリントを使い、アセットは外観だけを変えます。

GLB を読み込めない場合はパスを含む警告を出し、その描画では手続き型メッシュを使います。
修復したファイルは次の描画で読み込めます。取得時に三角形数を上限以下に減らせなかった場合は、
そのアセットの取得失敗として報告し、既存の GLB を保持します。

### メッシュとフットプリントの対応 {#asset-fit}

衝突判定器とプランナが固体として扱うフットプリントを正とします。
`scale_mode` はメッシュをフットプリントに合わせる方法であり、その逆ではありません。

- `stretch` — 非一様に拡大縮小し、フットプリントと高さを正確に埋めます。本当に平らなパネルだけに使います。
- `uniform` — フットプリントの **xy** に等方的に収め、意図的に **`entity.height` より高くなることを許容**します。
  その高さはカタログ上の意味的な角柱の高さで、上限ではありません。ベンチの 0.45 m は座面です。
  そこに制限すると 1.6 m のモールのベンチが 0.59 m、衝突長方形の 37% に縮みました。
  正方形のフットプリントでも接するのは一軸だけとなりえます。これは幾何学的な性質なので、
  テストは充填率ではなく制約となる軸への接触を確認します。
- `repeat` — 同じ xy フィットを行い、長軸に沿って歪めずに繰り返します（単体でなく列を表すフットプリント用）。
  フィットが単位物体を長軸以内に制限するため、単位物体がはみ出さないことを不等式で保証します。
  以前は 2.06 m の座席モジュールがタイル数判定を通り、1.6 m のベンチ枠をはみ出していました。
- `height` — `entity.height` を基準にする唯一のモードで、フットプリントからはみ出せる唯一のモードです。
  街灯、樹木、彫像で使います。表示専用で、衝突判定はフットプリントのままです。
  樹冠はロボットの上を通りますが、彫像の裾はそうではありません。
  ロボット高より低い形状の制限は未対応です。

## レンダリングとシステム固有の注意点 {#quirks}

| 項目 | 内容と理由 |
|---|---|
| EGL / glvnd | pyrender（および CUDA）のインポート前に `PYOPENGL_PLATFORM=egl` を設定します。conda の `libopengl` により EGL と GL が同じ glvnd ディスパッチを通ります。ソフトウェアの代替は OSMesa（`PYOPENGL_PLATFORM=osmesa`）ですが、pixi が `mesalib` を同梱するのは macOS（osx-arm64）だけで、Linux ではシステムの libOSMesa が必要です。この切替は `pixi shell` に入った後で `PYOPENGL_PLATFORM=osmesa` を設定し Python を直接実行した場合だけ有効です。`pixi shell` 前の export や `pixi run` タスクでは、Linux の activation が再び `egl` を設定し、`clean-env` がシェルの環境変数を除きます。`probe_gl()` が 16×16 のオフスクリーン描画で確認します。`EGL_DEVICE_ID` が未設定なら、この確認を EGL デバイスごとに順に行い、最初に描画できたものを使います。pyrender は `EGL_DEVICE_ID`（既定は 0）のデバイスを開きますが、WSL2 ではデバイス 0 が `render` / `video` グループに属さないユーザーには開けない `/dev/dri` ノードで、後ろの D3D12 デバイスは動くためです。`EGL_DEVICE_ID` を自分で設定するとそのデバイスを使い、探索は行いません。ホスト側の対処は `sudo usermod -aG render,video $USER` の後に `wsl --shutdown` です。 |
| PyOpenGL の固定 | pyrender は Python 3.12 で動かない `PyOpenGL==3.1.0` を要求するため、`3.1.6` に上書きしています。 |
| numpy 1 ↔ 2 | `pixi.toml` は default の render 環境も含め NumPy を固定しません（`"*"`）。ROS/full は RoboStack の NumPy 2 スタックを使います。core は両方で有効な API を使い、`render/_gl.py` が pyrender 用に `np.infty` を復元します。現在 `numpy<2` 制約はありません。 |
| ROS の分離 | ROS タスクは `ROS_DOMAIN_ID=42` で DDS 通信を分離します。外部 ROS ノードからブリッジに接続するときだけ一致させてください。 |
| macOS（osx-arm64） | default 環境は Apple Silicon 上にネイティブでインストールできます。`ros` と `omnivla` の feature と対応環境は linux-64 専用です。描画には Mesa のソフトウェア OSMesa（`mesalib<25`。Mesa 25 で OSMesa が削除）を使います。conda-forge が選ぶのは最適化された llvmpipe でなく参照ラスタライザ **softpipe** です。負荷と回避策は次の項を参照してください。`render/_gl.py` は pyrender の固定の 2 倍 Retina ビューポートスケールを無効化します。これがないと darwin のヘッドレス描画が縮小・移動します。 |
| macOS native GL | `pixi run gl -- <script> …` は `WAYMARK_GL=pyglet` を設定し、`render/_gl.py` が `PYOPENGL_PLATFORM` を解除します。pyrender はこの変数が**存在しない**とき `PygletPlatform` を選びます。activation 自体が変数を設定するため別の変数が必要です。Apple の GL（`4.1 Metal`）を使うと、supermarket の 320×240 `front_rgb` は 8238 ms → 23 ms、`--quality high` は 69 s → 173 ms になり、4 種類のカメラキーすべてがアンチエイリアスの差以内で OSMesa と一致します。明示指定が必要です。pyglet は WindowServer 接続を必要とし、SSH、`launchd`、CI、**ディスプレイのスリープだけでも** CoreGraphics のアクティブディスプレイ一覧が空となり `IndexError` を起こします。無人実行には `caffeinate -d` を使ってください。 |

### レンダリング依存の更新時の確認 {#rendering-dependency-update-checks}

次の固定は `render` feature が有効な環境に適用します。ただし `mesalib` は `osx-arm64` のみに導入します。

| 採用値 | 維持する理由 | 更新前の確認 |
|---|---|---|
| `pyrender==0.1.45` | レンダラはこの版の内部実装に依存します。GL 初期化（`src/waymark_sim/render/_gl.py`）は削除された NumPy の `np.infty`、macOS のビューポート倍率、シャドウマップ定数を修正します。これらと[シェーダ fork](rendering.md)を確認するまで基準を維持します。それ以外にこの正確な版が必須という根拠はありません。 | Linux EGL と macOS OSMesa/native GL で `pixi run test-render` を実行し、シム削除前にシェーダ差分、ビューポートサイズ、影、NumPy 2 対応を確認します。 |
| PyOpenGL override `==3.1.6` | [pyrender 0.1.45 の宣言][pyrender-deps]は `==3.1.0` を要求します。`pixi.toml` のコメントがその版での Python 3.12 `glGenTextures` ctypes ハンドラの失敗を報告しているため上書きしています。`3.1.6` だけが動くと証明したものではなく、緩和は未検証です。 | 各対応 GL プラットフォームで Python 3.12 のテクスチャ生成と `pixi run test-render` を確認します。 |
| `mesalib<25` | `pixi.toml` のコメントに Mesa 25 で OSMesa が削除されたとあり、この上限で macOS のヘッドレスソフトウェアバックエンドを維持します。pyrender の依存固定ではなく、プロジェクトのプラットフォーム制約です。 | 上限を上げる前に、選択パッケージが `libOSMesa` を提供し、画面なしでヘッドレス描画できることを確認し、macOS で `pixi run test-render` を実行します。 |

[pyrender-deps]: https://github.com/mmatl/pyrender/blob/efb663894de2ff4eec8310338a083da845099ae6/setup.py
