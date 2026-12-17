<!-- translation-source: 4a400d9cb239f88aca3a1d0aa3608458ba059628 -->
<!-- translation-source-sha256: 194e0e7510e2fd475767e3b8386c69ac8a81220e231d70d5668c1056a2e47065 -->
# タスクと品質 {#tasks-quality}

## pixi タスク {#pixi-tasks}

| タスク | 内容 |
|---|---|
| `pixi run check-hooks` | フォーマット確認 + lint + 型チェック + 全テスト |
| `pixi run test` / `format` / `lint` / `typecheck` | 個別の開発タスク（ruff + mypy + pytest） |
| `pixi run actions-lock` / `actions-lock-check` | GitHub Actions の lockfile を再生成 / workflow と上流リポジトリに照らして検証（ホスト側の認証済み `gh` と `actions-lock` 拡張が必要） |
| `pixi run test-ci` / `test-render` | CI のテスト（`ros` / `omnivla` / `render` を除外）/ `render` テストのみ |
| `pixi run test-ci-docs` / `docs-only-change -- <base-ref>` | ドキュメントのみの PR が CI で実行するテスト（`docs` マーカー）/ `<base-ref>` との差分がすべて `docs/` 内か `zensical.toml`、`zensical.ja.toml` なら終了コード 0 |
| `pixi run gen-maps` | 全レシピ・シードのフロアマップタイル → `out/floormaps/` |
| `pixi run gen-world` | 1 ワールドの全成果物 → `out/<world_id>/` |
| `pixi run world-document` | レシピ（既定は restaurant、seed 0）を出力し、グリッド・エンティティの往復確認とプレビューを `out/world_document/` に保存。`--document FILE` は編集したレイアウトを検証し、`--document FILE --json` は構造化結果1件を出力。段階・エラー・プレビューの動作は[使い方](../world-document.md#usage)を参照。 |
| `pixi run world-document-schema` | ローダーのキー、エンティティフラグ、カタログから `docs/schema/world_document.schema.json` を再生成（[エディター用 JSON Schema](../world-document.md#json-schema-for-editors)） |
| `pixi run world-editor -- <doc.yaml>` | ブラウザーでワールドドキュメントを編集（`--host` は既定で `127.0.0.1`、`--port`、`--seed`）。すべての編集を `generate_world` ゲートで検査し、不合格なら `save` を拒否（[ワールドドキュメントの編集](../env-api.md#world-editor)） |
| `pixi run catalog` | 全カタログカテゴリの `names`、`height`、`landmark`、`texture`、`color_choices` と、同梱レシピの seed 0–2 で使われるフットプリント `size: [w, d]`（頻度上位 5 件とレシピ）を表示。`--json` はワールドドキュメントを作るエージェント向けに同じ情報を配列で出力（[エンティティレコード](../world-document.md#entity-records)） |
| `pixi run oracle-eval` | 閉ループ A* オラクル評価（成功率 / SPL） |
| `pixi run render-preview` | カメラプレビュー一覧（pinhole/wide/fisheye × 4 視点） |
| `pixi run recipe-examples` | 同じ条件のフロアマップ、初期前方視点、生成された指示文を1レシピ分出力（[実例](../recipes.md)） |
| `pixi run gl -- <args>` | macOS で <code>python &lt;script&#124;-m module&gt; …</code> をソフトウェア OSMesa の代わりにネイティブ GL で実行。桁違いに速く、GUI セッションが必要（[描画とシステムの注意点](../getting-started.md#quirks)） |
| `pixi run fetch-assets` | CC0 メッシュアセットをダウンロード・正規化（`--only CAT`、`--force`） |
| `pixi run fetch-textures` / `fetch-all` | CC0 写真 PBR マップセット / 両種のアセットをダウンロード（`--only SLOT`、`--update-hashes`） |
| `pixi run polyhaven-entry` | Poly Haven モデルのマニフェストブロックを表示（`--slug`、`--category`、`--res`、`--scale-mode`、`--single-instance`） |
| `pixi run capture-astar` / `-e omnivla capture-omnivla` / `-e full capture-nav2` / `-e vlm capture-vlm` | 方策別デモ動画を描画。既定は `docs/img/demo_*.{gif,mp4}`、実験では `--out` と `--stem` で保存先を変更（[録画ガイド](../recording.md)） |
| `pixi run sim` | シミュレーション + 方策 + viser（`--policy …`、バッチ用 `--headless`） |
| `pixi run -e omnivla sim-omnivla` | OmniVLA で駆動するシミュレーション + viser |
| `pixi run -e vlm sim-vlm` | API の背後にある VLM で駆動するシミュレーション + viser（`--vlm-backend`、`--vlm-map`、`--vlm-thinking`。`configs/env/<backend>.env` が必要） |
| `pixi run -e omnivla omnivla-download` / `omnivla-smoke` / `omnivla-eval` | チェックポイント取得（約 16 GB）/ 1 回の順伝播 / 閉ループ評価 |
| `pixi run -e full sim-nav2` | シミュレーション + Nav2 閉ループ（`/cmd_vel` で駆動）+ viser |
| `pixi run -e ros bridge` / `nav2` / `rviz` | 単独 sim↔ROS ブリッジ / 最小 Nav2 スタック / RViz |
| `pixi run -e ros nav2-eval` | バッチ Nav2 閉ループ評価（シードごとに新規スタック） |
| `pixi run -e ros test-ros` / `-e omnivla test-omnivla` | ROS / OmniVLA 結合テスト |
| `pixi run docs-serve` | `http://127.0.0.1:8000` でサイトをライブプレビュー（Zensical、`docs` 環境） |
| `pixi run docs-build` | `zensical build --clean --strict` で `site/` にビルド。ページリンクやアンカーの破損で失敗 |

`docs-serve` の待受中は Ctrl+C で停止できます。ポートを解放し、Python の
トレースバックの代わりに短い終了メッセージを表示して、終了ステータス `130` で終了します。
Python スクリプトを直接起動した場合、`subprocess` でもシグナルによる戻り値 `-2` ではなく
`130` を返します。pixi 自体は SIGINT による終了を報告することがあります。

## テストマーカー {#test-markers}

Pytest マーカーは環境別テストの実行条件を指定します。`ros` は ros 環境、`render` はオフスクリーン GL（linux-64 ではホストの EGL ドライバー。pixi の OSMesa 代替実装は osx-arm64 のみ）、`slow` は 30 秒超、`omnivla` は omnivla 環境 + GPU + チェックポイントが必要です。既定の `pixi run test` は `ros` と `omnivla` **以外**をすべて実行します。

`docs` マーカーはワールドドキュメントの例、翻訳の鮮度、プレビューサーバーなどの
ドキュメント検査を選択します。`assets` マーカーはダウンロード済みの GLB を検証するテストを選択します。

## 継続的インテグレーション {#continuous-integration}

`.github/workflows/ci.yml` はすべての PR と `main` への push で、GitHub の `ubuntu-latest` ランナーとロック済み pixi `default` 環境を使います。

```bash
pixi run format-check
pixi run lint
pixi run typecheck
pixi run test-ci        # ドキュメントのみの PR では pixi run test-ci-docs
```

PR のテスト手順は、まず `pixi run docs-only-change origin/<base>` を実行します
（そのため checkout は全履歴を取得）。全変更が `docs/` 内、`zensical.toml` または
`zensical.ja.toml` なら `pixi run test-ci-docs` を実行します。それ以外の PR、`main` への
push、手動の `workflow_dispatch`、ドキュメントのみの判定に失敗した場合は、
`pixi run fetch-assets --only bench` に続いて `pixi run test-ci` を実行します。
通常の CI は、公開したオラクル評価との比較や複数 seed での生成などの `slow` テストも実行します。
ベンチの取得により、同梱マニフェストにあるベンチ 2 種で GLB のフットプリントを検証します。
フォーマット、lint、型チェックは毎回実行します。

ホスト型ランナーが必要な環境を用意できないため、3 つのマーカーを除外します。

| マーカー | CI が省略する理由 | 手元での実行 |
|---|---|---|
| `ros` | RoboStack ROS 2 `ros` 環境と DDS ネットワークが必要 | `pixi run -e ros test-ros` |
| `omnivla` | `omnivla` 環境、CUDA GPU、約 16 GB のチェックポイントが必要 | `pixi run -e omnivla test-omnivla` |
| `render` | `linux-64` の `default` は EGL のみ。activate 時に `PYOPENGL_PLATFORM=egl` を固定し、OSMesa（`mesalib`）は `osx-arm64` のみ。CI が用意しないホスト EGL ドライバーが必要 | `pixi run test`（または `pixi run test-render`） |

CI の成功は描画、ROS、OmniVLA の動作を保証しません。該当部分の変更をマージする前に、対応するテストを実行してください。

`.github/workflows/` のアクションは完全なバージョンタグで参照し、正確なコミットと
ソースリポジトリの識別情報を `.github/workflows/actions.lock` に記録します。
lockfile は composite action が内部で呼ぶアクションも対象にします。CI の `lockfile`
ジョブは pixi のテスト環境とは独立して、上流の出自の検証を含む公式の
`gh actions-lock --verify` を実行します。checkout は `persist-credentials: false` で
実行します。Dependabot（`.github/dependabot.yml`）が毎週、アクションのバージョンと
lockfile のエントリーをまとめて更新する PR を 1 つ作ります。公開から 7 日経った
リリースだけを提案します（`cooldown`。セキュリティ更新は待たずに提案されます）。

アクションを追加・変更するときは GitHub CLI をインストールして `gh auth login` で認証し、
リポジトリのルートで次のコマンドを実行してください。

```bash
gh extension install github/gh-actions-lock --pin v0.4.1
pixi run actions-lock
pixi run actions-lock-check
```

workflow の変更と生成された lockfile を一緒にレビューしてコミットしてください。
`actions.lock` は手で編集しません。Dependabot は既存のエントリーを更新しますが、新規
workflow は登録しないため、workflow を追加したときも生成コマンドを実行してください。
両タスクはホストの `gh` と認証情報を使うため、`clean-env` は使いません。
オフラインの網羅性チェックには `gh actions-lock --verify-local` を使えますが、上流の
出自は検証しません。再利用可能な workflow の呼び出し（`jobs.<job>.uses`）は引き続き
コミット SHA の全桁で固定します。その依存は呼び出し先リポジトリの lockfile の対象です。
コンテナーイメージも引き続き `@sha256:` ダイジェストが必要です。GitHub の
[lockfile ガイド](https://docs.github.com/en/actions/how-tos/secure-your-work/lock-workflow-dependencies)を参照してください。

どちらのワークフローも古い実行をキャンセルするのは PR のときだけなので、Pages デプロイが途中で止まることはありません。CI は push をブランチ単位ではなくコミット単位でまとめるので、`main` へのマージが続いても、待機中の実行が後のマージに置き換えられず、それぞれのコミットで全テストが走ります。共有の pixi キャッシュに書き込むのは `main` での実行（push と手動実行）だけで（`cache-write`）、PR の実行は読むだけです。

## 依存のクールダウン {#dependency-cooldown}

`pixi.toml` は `exclude-newer = "7d"` を設定しています。pixi は依存を解決するとき、
公開から 7 日以内の conda と PyPI のリリースを候補から外します。乗っ取られたリリースや
壊れたリリースが `pixi.lock` に入る前に、上流で見つかって取り下げられる時間を確保するためです。
上記の Dependabot の `cooldown` に対応する、pixi 側の設定です。pixi 0.85.0 以降が必要です
（`pixi.toml` の `requires-pixi`。CI の `pixi-version` も同じバージョンに固定しているので、
両方を一緒に上げてください。食い違うと `tests/test_workflow_pins.py` が失敗します）。古い pixi は、実行すべき `pixi self-update --version`
コマンドを示して止まります。

締め切りは相対期間なので、時間とともに自動で進み、更新は要りません。lock に入った
パッケージは古くなる一方なので、一度締め切りを満たした lock はその後も満たし続けます。
`pixi install --locked` と CI には影響しません。締め切りが効くのは、pixi が解決し直すとき
（`pixi add`、`pixi update`、`pixi lock`）だけです。git 指定の `transformers` と path 指定の
`waymark-sim` は対象外です。

セキュリティ修正などを早く取り込みたい場合は、そのリリースを例外にしてから、そのパッケージを
更新します。例外にするだけでは、lock のバージョンは変わりません。

```bash
pixi workspace exclude-newer exempt openssl==3.2.1   # この conda リリース（現時点で公開済みのもの）
pixi workspace exclude-newer exempt --pypi viser      # PyPI パッケージ（全リリース）
pixi update openssl viser                             # 例外にしたリリースを pixi.lock に取り込む
pixi workspace exclude-newer get                      # 締め切りと例外を表示
pixi workspace exclude-newer prune                    # 締め切りが追いついた例外を削除
pixi workspace exclude-newer unexempt --pypi viser    # 例外を手で削除
```

バージョンを指定した conda の例外は、その時点の時刻を自身の締め切りとして記録します。
そのため、すでに公開済みのビルドだけを通し、7 日経てば `prune` で削除されます。PyPI の
例外はパッケージの全リリースが対象で `prune` の対象にもならないので、リリースから 1 週間
経ったら `unexempt` で外してください。conda の例外は `exclude-newer` の行をインライン
テーブルに書き換え、PyPI の例外は `platforms` の後に `pypi-exclude-newer` の行を追加します。
例外の理由は、追加された行の上にコメントで書いてください。

`pixi.lock` で最も新しいパッケージより古い日付を締め切りに設定しないでください。pixi は
新しいパッケージだけを入れ替えるのではなく、すべての環境を最初から解決し直します。
バージョンは上がることも下がることもあります。

## 品質ゲート {#quality-gates}

テストは設計の前提となる不変条件を検証します。

- 同じシードでのワールドの同一性と `World → YAML → World` の往復一致。
- 成果物の決定性（同じシードの `world.json` / `floor_map.png` / 占有グリッド / `nav_graph.json` が同一）。
- LiDAR と解析解の一致、ロボットが壁を貫通しないこと、衝突時ロールバックの動作。
- ワールド↔ピクセルの往復誤差がマップの 1 セル未満。
- 全レシピ × 多数のシードでの連結性。nav graph の到達可能性と占有グリッド A* の一致（レシピ/A* グラフでは必須、スケルトン代替では不一致シードを保存する回帰テスト）。許可された全ゴールへの初期位置からの実際の A* 経路長が、直線距離だけでなく `MIN_START_GOAL_PATH_LENGTH` 以上。
- restaurant は常に両方のトイレを到達可能なゴールとして持つ。以前のように部屋語彙から抽選して片方だけ、または両方ともない状態を作らず、無条件で配置する。名前付きテーブルは 3 種類の座席数を網羅し、フットプリントは入口から奥へ単調に大きくなる。2/4/6 席の規則はビルダー自体で検査するため、レシピ未使用のフットプリントにも適用される。
- 装飾はエンティティの宣言高さではなく、設備が実際に描いた棚面に載る。XY 包含検査だけではこの結び付きを検知できない。
- 同梱の全 `nav_graph_hint` は設定だけの純粋関数（全シードでバイト単位に同一）で、全ノードがロボット半径で膨張したグリッドの自由空間内にある。床上障害物も避けて配置し、グリッドにない経路を hint が主張しない。restaurant では木ではなく格子であることも検査。
- 同梱 hint が全シードで同一であるため厳格な一致要件を実現できる。hospital の廊下帯にはシード依存障害物がなく、各独立棟を環状廊下が囲むのでネットワークは木にならない。
- 看板は *visual* ジオメトリのみに出現し、衝突 / LiDAR / semantic メッシュや占有グリッドに影響しない。ビットマップもプロセス内で決定的。
- 描画時の建築にも同様に、`_arch/` と `_dress/` のキーが entity ID と衝突せず、*visual* 以外に現れず、どの品質でシーンを作っても `world.yaml` と占有グリッドはバイト単位で同一。
- ファサードのガラスや出っ張りが看板に重ならず、衝突ポリゴンから `MAX_PROJECTION` を超えて突出せず、プリミティブ数が最大 2（描画呼び出し数の設計を守る警報）。
- 設備は自身のフットプリントと高さに厳密に収まり、非 visual 用途には出ず、`fast` では空になる。装飾はホストのフットプリントから出ないため、エンティティにする必要がない。
- ロボットは自身の衝突円や `ROBOT_HEIGHT` から出ず、プリミティブ数は 6 以下。どの用途でも `world_meshes` に入らず、自我カメラは外殻内にある。そのため `camera_obs` は `front_rgb` / `goal_rgb` でロボットを隠し、外部視点では表示する。
- 全レシピ × シードで外殻と床の輝度差が 0.30 以上（閾値の置き方ではなく達成したコントラストを検査）。`fast` と `high` で選択は同一。床テクスチャ未取得時は明るい外殻にフォールバック。
- 床上障害物は**追加のみ**。5 レシピ × 4 シードで、追加しても既存エンティティ、初期位置、ゴールは動かない。専用 `named_rng` サブストリームの目的はこの保証。
- ダウンロードアセットが三角形予算を超えず、エンティティ・地面・建築・看板のどのメッシュも `metallicRoughnessTexture` を持たない。
- 取得した全 GLB は実際の配置フットプリントに適合すると内部に収まり、少なくとも 1 辺に接する（`uniform` / `repeat` / `stretch`。`height` は意図的に除外し z のみ固定）。反復 `repeat` 単位は長軸から出ない。フットプリント適合型は最大クラスタと下部の支持構造ですべての部品を覆い、**切り落とすものが残らない**。これは定数に頼らず、将来の展示用 GLB を単一物体として適合させないための保護。
- 全スロットは未取得でも正常にフォールバックし、新規 clone やテストにネットワークは不要。
- 照明リグが pyrender のライト数予算内で、点光源に影を要求せず、指向性光を上向きにせず、影の領域が日向より測定可能な程度に暗い。
- 全カタログカテゴリに `SurfaceFinish` があり、識別用の着色は指示生成器が色名を使うカテゴリと `store` / `building` の業種配色に適用。どの材質にも `metallicRoughnessTexture` はない。PBR マップは GLB 往復で保持され、どのレシピでもビューアーにアップロードするもの（地面を含む）に occlusion map は残らず、normal と base-colour map は保持。
- fork したシェーダーは `mesh.frag` の ACES 部分以外 pyrender とバイト単位で同一。トーンマッピングが白飛びを測定可能な程度に減らす。
- Gymnasium `env_checker`、ruff format + lint、5 レシピ × 20 シードで純粋 A* オラクル成功率 95% 以上。

!!! note
    `pixi run check-hooks` ですべてまとめて実行できます。

## プロファイリング {#profiling}

対話ループは `pixi run sim -- --timing` で各段階（policy · step · viz · pip · sleep）の所要時間と実効ステップ周波数を 25 ステップごとに出力します。`sleep(max(0, t_next - now))` による締切ベースのペーシングなので、`--speed 1.0` で正常なら 5.00 Hz となり余裕時間は `sleep` に現れます。処理が飽和すると `sleep ≈ 0` となり Hz が下がります。

フレームグラフ用に dev 機能に `py-spy` を含めています。pixi タスクは `clean-env` で動くので、コマンドをラップする代わりに実行中の PID にアタッチしてください。

```bash
pixi run sim &                                        # または別のエントリーポイント
pixi run py-spy record --pid $(pgrep -f run_sim.py) -o flame.svg
# ptrace_scope=1 のカーネルでは sudo -E .pixi/envs/default/bin/py-spy ... が必要
```

## ドキュメントの翻訳 {#documentation-translations}

両言語で `overrides/partials/source.html` のヘッダーテンプレートを共有します。リポジトリへのリンクとアイコンを維持し、GitHub のリリース・スター数・フォーク数の自動取得を無効にしています。このため、ドキュメントの閲覧は GitHub API のレート制限に依存しません。テンプレートの変更時もプレビューを再ビルドします。

言語切替では現在と同じページへ移動します。ビルドは表示用の言語アンカーを対応ページへ、head 内の alternate リンクを各言語のルートへ書き換えます。Zensical はこのルートを使って各 `sitemap.xml` を取得します。表示用アンカーは `target="_self"` を指定し、サイトマップが空でもテーマが明示的なページ URL に従うようにします。どちらも相対 URL のため、プレビューと GitHub Pages のサブパスで動作します。テーマ変更時は `development/tasks/` などの下層ページから、言語切替先とサイトマップ取得先の両方を確認してください。

`docs/` 以下の英語ページを正本とします。日本語ページは `docs/ja/` 以下で同じパスを使います。たとえば `docs/development/tasks.md` は `docs/ja/development/tasks.md` に対応します。本文を翻訳し、コード、コマンド、識別子、設定キーはすべて原文どおりに保ってください。リンクを維持するため、翻訳した見出しには英語版のフラグメント ID を明示的なアンカーとして残します。画像は両言語で `docs/img/` を共有し、`docs/ja/` 以下に複製しません。

ページを追加・削除・移動するときは `zensical.toml` と `zensical.ja.toml` のナビゲーション構造を揃えてください。日本語設定には対応する日本語のパスとラベルを使います。

```bash
pixi run -e docs docs-build --strict
pixi run -e docs docs-serve
pixi run -e docs docs-check-translations
pixi run -e docs docs-check-translations --strict
```

ビルドコマンドは英語サイトを `site/`、日本語サイトを `site/ja/` に生成します。`--strict` はページリンクやアンカーの破損をエラーにします。プレビューは両言語を配信し、ファイル編集時に再ビルドしてページ全体を再読み込みします。翻訳チェックは翻訳の不足や古いソースメタデータを警告します。CI では警告モードで実行します。任意の `--strict` コマンドは問題があると非ゼロ終了し、手元のチェックを必須ゲートにできます。

各日本語ページの先頭にソースメタデータを置きます。

```markdown
<!-- translation-source: FULL_BASE_ENGLISH_COMMIT_SHA -->
<!-- translation-source-sha256: SHA256_OF_CURRENT_ENGLISH_BYTES -->
```

基点となる英語ページの完全なコミット SHA と、現在の英語ファイルのバイト列に対する SHA-256 を記録します。次のコマンドで取得できます。

```bash
git log -1 --format=%H -- docs/PAGE.md
sha256sum docs/PAGE.md
```

日本語のコントリビューションページはルートの `CONTRIBUTING.md` スニペットも展開します。そのため、取り込んだソースもメタデータで追跡します。

```markdown
<!-- translation-include: CONTRIBUTING.md FULL_BASE_INCLUDE_COMMIT_SHA -->
<!-- translation-include-sha256: CONTRIBUTING.md SHA256_OF_CURRENT_INCLUDE_BYTES -->
```

これらの値には `git log -1 --format=%H -- CONTRIBUTING.md` と `sha256sum CONTRIBUTING.md` を使います。英語ページか取り込み元のどちらかが変わったら、日本語訳をレビューして更新してください。メタデータはそのレビュー後に更新します。ハッシュだけを新しくすると、古くなった翻訳を見逃します。
