<!-- translation-source: 0429fa11f0f75130c8ff4358921cfb2e30991126 -->
<!-- translation-source-sha256: 0b4757260777604b39e101dd122b0ccfcf8ad83656aec09684f14eff6d4af5d5 -->
<!-- translation-include-sha256: CONTRIBUTING.md 5898b01fc3dfae1deac28ce9cfbe26e38f189e7a65bef660ea72070d7d71764b -->
<!-- translation-include: CONTRIBUTING.md 4a400d9cb239f88aca3a1d0aa3608458ba059628 -->
# コントリビューション {#contributing}

waymark-sim に関心をお寄せいただきありがとうございます。このページでは、開発環境の準備、チェックの実行、変更がマージされるまでの流れを説明します。英語版は GitHub とドキュメントサイトで同じ文章を使うため、リンクはすべて絶対 URL になっています。

## 環境の準備 {#set-up-the-environment}

すべてプロジェクト内の [pixi](https://pixi.sh)（0.85.0 以降）環境にインストールします。`pip install` は不要です。

```bash
git clone https://github.com/CyberAgentAILab/waymark-sim.git
cd waymark-sim
pixi install              # デフォルト環境: sim core + render + viser
pixi install -e docs      # ドキュメントサイトを編集する場合のみ
```

オプションの `ros`、`omnivla`、`full` 環境とアセットのダウンロードについては、[セットアップと環境](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/getting-started.md)を参照してください。

## チェックの実行 {#run-the-checks}

プルリクエストを開く前にチェックを実行してください。

```bash
pixi run check-hooks      # フォーマット確認 + lint + 型チェック + テスト
```

`pixi run format`、`pixi run lint`、`pixi run typecheck`、`pixi run test` は個別にも実行できます。CI は `format-check`、`lint`、`typecheck` と `pixi run test-ci` を実行します。最後のタスクは `ros` と `omnivla` に加え `render` も除外するため、CI の成功は描画、ROS、OmniVLA の動作を保証しません。該当箇所を変更した場合は、対応するテストを手元で実行してください。

### テストマーカー {#test-markers}

`pixi run test` は `ros` と `omnivla` 以外をすべて実行します。`render` には
動作するオフスクリーン GL が必要で、`slow` は30秒以上かかります。
各環境の要件と実行方法は[テストマーカー](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/tasks.md#test-markers)を参照してください。

### 個別テストの実行 {#running-individual-tests}

開発中は全テストではなく、変更に関係するテストだけを実行してください。

```bash
pixi run test tests/test_collision.py                         # 1 ファイル
pixi run test tests/test_collision.py::test_free_space_motion  # 1 テスト
pixi run test -k lidar -m "not slow and not ros and not omnivla"  # キーワードで選択し、遅いテストを除外
```

直接 `pixi run pytest` を呼ぶ代わりに pixi タスクを使ってください。各タスクは `clean-env` の下で動作し、シェルで読み込んだシステム ROS が環境に混入することを防ぎます。2 つ目の `-m` はタスク自身のマーカーフィルターを置き換えるので、そこにも `not ros and not omnivla` を含めてください。

全タスクは[タスクと品質](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/tasks.md)にあります。

## ブランチ、コミット、プルリクエスト {#branches-commits-and-pull-requests}

1. 既存のものがなければ、変更を説明する **issue を先に作成**します。
2. **`main` からブランチを作成**します。名前は `<type>/<issue-number>-<short-description>`（例: `feat/42-lidar-noise`、`fix/77-robot-radius-keyerror`）とします。
3. **[Conventional Commits](https://www.conventionalcommits.org/) 形式でコミット**します。形式は `<type>: <description> (#<issue-number>)`、種類は `feat`、`fix`、`docs`、`refactor`、`test`、`ci`、`chore` などです。各コミットは 1 つの変更に絞ってください。
4. **`main` に対するプルリクエストを開き**、タイトルも同じ形式にしてテンプレートを埋めます。マージ時に issue が閉じるよう、`Closes #42` のようなキーワードを含めてください。
5. チェック成功後、メンテナーがレビューしてマージします。

## ドキュメント {#documentation}

ドキュメントサイトは [`docs/`](https://github.com/CyberAgentAILab/waymark-sim/tree/main/docs) 内の Markdown から [Zensical](https://zensical.org/) で生成します。ナビゲーションは [`zensical.toml`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/zensical.toml) にあります。機能や仕様を追加・変更する場合は、同じプルリクエストで対応するページを更新してください。

```bash
pixi run -e docs docs-serve   # http://127.0.0.1:8000 でライブプレビュー
pixi run -e docs docs-build   # site/ に厳格ビルド。ページリンクやアンカーの破損で失敗
```

厳格ビルドは `docs/` 内のページ間リンクを検査しますが、英語版のこのガイドはスニペットとして取り込まれ、絶対 GitHub URL を使っているため、そのリンクは検査しません。変更時には手動で確認してください。

ワールドレシピの追加には専用の[レシピの追加](https://github.com/CyberAgentAILab/waymark-sim/blob/main/docs/development/adding-a-recipe.md)ガイドがあります。

## ライセンス {#license}

waymark-sim は [Apache License 2.0](https://github.com/CyberAgentAILab/waymark-sim/blob/main/LICENSE) で公開されています。投稿するコントリビューションも同じ条件（ライセンスの第 5 条）で許諾されるため、CLA への署名や `Signed-off-by`（DCO）行の追加は不要です。

`src/`、`scripts/`、`tests/` 内のすべての Python ファイルの先頭（shebang がある場合はその次の行）には SPDX 行を置きます。

```python
# SPDX-License-Identifier: Apache-2.0
```

移植コードの出典を [`NOTICE`](https://github.com/CyberAgentAILab/waymark-sim/blob/main/NOTICE) に記録します。
移植元の別ライセンスが適用される場合は、`Apache-2.0 AND MIT` のようにファイルの SPDX 式へ含め、
`tests/test_spdx_headers.py` の `PORTED_FILE_LICENSES` に同じ式を登録します。
プロジェクトの Apache-2.0 で移植することが承認されたコードには、このテストが検査する既定の SPDX 式を使います。
