<!-- translation-source: 0486102ce238583ecf36df121ffe2423fd53ca24 -->
<!-- translation-source-sha256: f48ccedd347c3c5077d934e627deeb49430cba72f7ffa4aa247279e32e47fdc0 -->
# ワールドドキュメント形式 {#world-document}

エクスポート・編集・検証・実行の短い手順は、
[レイアウトを編集する](user-guide.md#edit-a-layout)を参照してください。

ワールドドキュメントは、手で編集するための固定ワールドを記述した短い YAML ファイルです。エンティティはアセットカタログに対する差分で記述し、ファイルにシードは含みません。読み込み時には、レシピと同じ `generate_world` の検証ゲートを通します。形式の実装は `src/waymark_sim/gen/world_document.py` にあります。`pixi run world-document` でエクスポートし、テキストエディターまたは[ブラウザーエディター](env-api.md#world-editor)で編集できます。
{ .lead }

この YAML ではなく環境側で指定する設定は、
[設定リファレンス](configuration.md#world-document-boundary)を参照してください。

```mermaid
flowchart TB
  recipe["レシピ"] --> export["world-document<br/>出力"]
  export --> yaml["YAML レイアウト"]
  yaml --> edit["テキストまたは world-editor<br/>編集"]
  edit --> check["world-document<br/>--document FILE<br/>検証"]
  check -- "エラー" --> edit
  check -- "成功" --> load["generate_from_document<br/>World"]
  load --> env["WaymarkEnv(world=world)<br/>実行"]
```

レイアウトを出力または作成し、編集・検証後に Python から読み込みます（[使い方](#usage)）。
`pixi run sim` はレシピからワールドを生成するコマンドで、ドキュメントファイルを受け付けません。

## ドキュメントと完全ダンプ {#document-or-full-dump}

意図や seed/config による変化を記述する場合は、[ワールドのインタビュー](world-interview.md)
で YAML 設計仕様と Python レシピを作成します。その spec は別形式です。
このページと JSON Schema は固定ワールドドキュメント専用です。

このリポジトリには、用途の異なる2つのワールド用 YAML 形式があります。

| | 完全ダンプ（`core.serialization`） | ワールドドキュメント（`gen/world_document`） |
|---|---|---|
| 保持する内容 | `World` 全体: ゴール、指示、ナビゲーショングラフのヒント、`world_id`、`meta`、全エンティティフィールド | レイアウトのみ: 境界、開始位置、`robot_radius`、領域、エンティティ、そのまま引き渡す設定キー |
| エンティティ | カタログとの差分ではなく、`Entity` の全フィールドを絶対値で記録（省略可能なフィールドが空または既定値なら省略） | エンティティのカタログカテゴリと異なるフィールドだけ |
| 読み込み | `world_from_yaml`: 厳密な往復変換、検証なし | `generate_from_document`: `generate_world` の検証ゲートを通す |
| 用途 | 生成したワールドの厳密な保存・再読み込み、または Python で編集したワールドのスナップショット | レイアウトを作成・手動編集し、レシピと同じ検証を受ける |

同一の `World` を復元する必要がある場合は完全ダンプを使います。自分でレイアウトを書く場合はドキュメントを使います。ゲートがロボットに利用できないレイアウトを拒否し、ゴールと指示を導出します。

## エディター用 JSON Schema {#json-schema-for-editors}

[ワールドドキュメントの JSON Schema](../schema/world_document.schema.json) は draft 2020-12 を使用します。ローダーのキー、必須フィールド、数値配列の長さ、`size` / `footprint` の排他的な形状指定、エンティティフラグ、カタログカテゴリを記述しています。各カテゴリの説明には、カタログ上の名前、高さ、ランドマークの既定値が含まれます。エージェントがドキュメントを書く前に有効なキーを選ぶ助けになり、エディターでは補完や未知のキー・カテゴリの警告に使えます。

VS Code の YAML 拡張機能（yaml-language-server）では、`out/world_document/world_document.yaml` にエクスポートしたファイルの先頭行に、次のコメントを置きます。

```yaml
# yaml-language-server: $schema=../../docs/schema/world_document.schema.json
```

パスは YAML ファイルからの相対パスです。別の場所に置く場合は調整してください。ビルド済みサイトでも、サイトルートからの相対パス `schema/world_document.schema.json` で JSON を配信します。共有のスキーマ URL が必要なら、デプロイしたサイトの URL を使ってください。

ローダーのキー、エンティティフラグ、カタログを変更したら再生成します。

```bash
pixi run world-document-schema
```

テストでは、生成したスキーマがリポジトリ内のファイルと一致すること、および同梱する全レシピの seed-0 エクスポートが検証を通ることを確認します。ローダーにキーを追加する場合は、そのスキーマも定義する必要があります。未対応のキーを黙って省略せず、再生成を失敗させます。元からある4つの引き渡し用設定キーは、ドキュメントローダーが値をそのまま渡すため、制約を設けていません。`instruction_target` は文字列のエンティティ ID であり、ローダーが追加でランドマークへの所属を確認します。

スキーマが確認するのは構文です。ID の重複、到達可能性、配置などのワールドの制約には、引き続き `generate_from_document` とその `generate_world` ゲートによる読み込みが必要です。スキーマ検証はこれらの確認を代替しません。

## トップレベルのキー {#top-level-keys}

| キー | 必須 | 値 |
|---|---|---|
| `bounds` | はい | メートル単位の `[xmin, ymin, xmax, ymax]`。移動可能領域はこの箱から衝突対象エンティティを除いた領域 |
| `spawn` | はい | ロボットの開始姿勢 `[x, y, yaw]` |
| `robot_radius` | はい | メートル単位のロボット半径。ゴール姿勢とゲートの膨張グリッドに使用 |
| `entities` | はい | [エンティティレコード](#entity-records)のリスト |
| `regions` | いいえ | [領域レコード](#region-records)のリスト。既定ではなし |
| `map_resolution` | いいえ | 設定へそのまま引き渡す値（ゲート、環境の占有・経路計画グリッド、ナビゲーショングラフの占有グリッド解像度。ゲートの既定値は `0.05`）。環境のフロアマップ観測はこの値を使わず、`WaymarkEnv(floor_map_resolution=…)` を使用 |
| `instruction_target` | いいえ | 指示に使用するランドマークのエンティティ ID。別のゴールへのフォールバックはなし |
| `lang` | いいえ | そのまま引き渡す値（指示の言語。ゲートの既定値は `en`） |
| `outdoor` | いいえ | そのまま引き渡す値（レンダラー用） |
| `lidar_range_max` | いいえ | そのまま引き渡す値（環境用） |

設定キーはレシピの外で、パイプライン、環境、レンダラーが読みます。エクスポーターは元のワールドの設定に含まれるキーだけを書き出します。

下の例の盛り付け台を指示の対象にするには、`instruction_target: kitchen_prep_1` を設定します。これは `world.goals` を変更せずに指示対象を選択します。省略するとシードに基づくゴール選択を維持します。Python のレシピでも同じ設定キーを使えます。ブラウザーエディターは、固定したエンティティの削除、名前変更、ランドマークフラグの解除を、履歴や表示ワールドを変更する前に拒否します。

## エンティティレコード {#entity-records}

```yaml
- id: kitchen_prep_1                 # required, unique
  category: service_counter          # required, a key under `categories:` in the catalog
  at: [12.2, 18.1, -1.5707963267948966]  # required, [x, y, yaw] of the centre
  size: [0.8, 4.0]                   # required, [width, depth] before rotation
  names: {en: plating counter, ja: 盛り付け台}
  semantics: {use: prep}
```

| キー | 必須 | 省略時の既定値 |
|---|---|---|
| `id` | はい | |
| `category` | はい | |
| `at` | はい | |
| `size` | `size` / `footprint` のいずれか | 中心を原点とする矩形の `[width, depth]` |
| `footprint` | `size` / `footprint` のいずれか | 下記のローカル座標系の反時計回りの多角形頂点 |
| `height` | いいえ | カテゴリの `height` |
| `color_rgb` | いいえ | カテゴリの `color_rgb`。色付けしない場合は `null` |
| `texture` | いいえ | カテゴリの `texture` |
| `names` | いいえ | カテゴリの `names`（`{en: …, ja: …}`）。名前のないエンティティは `{}` |
| `semantics` | いいえ | `{}` |
| `landmark` | いいえ | カテゴリの `landmark`。`true` でエンティティをゴールにする |
| `flags` | いいえ | すべて `true`。`collidable`、`lidar_visible`、`camera_visible`、`floorplan_visible` のうち変更するものだけを指定 |

`category` は `src/waymark_sim/assets/catalog/landmarks.yaml` の `categories:` 以下のキーである必要があり、カテゴリの既定値はその項目から取得します。全カテゴリの既定値と、同梱レシピが実際に使う `size` を確認するには、`pixi run catalog` を実行します（機械可読の配列には `-- --json`）。同じカテゴリでもレシピによってサイズが異なるため（テーブルは席数に応じて大きくなるなど）、カタログには既定のサイズがありません。表示するサイズは選択肢となる観測値であり、推奨値ではありません。浮動小数点の誤差で同じサイズが重複しないよう、観測サイズは小数点以下3桁（ミリメートル）に丸めて集計します。`geom_overrides`、`z_offset`、矩形でないフットプリントを持つエンティティは矩形サイズの観測から除外し、既存の `--json` フィールド `unexportable` に数えます。表では `N not expressible` のラベルを維持します。ここで表現できないというのは矩形サイズとしての意味です。矩形でないフットプリントもドキュメントの多角形としてはエクスポートできます。全レシピのシード0–2を生成するため、一覧には数秒かかり、キャッシュはしません。エクスポーターは既定値と異なるフィールドだけを書きます。そのためエクスポートした壁には `id`、`category`、`at`、`size`、`names: {}` だけが必要です。最後の項目は、壁自体には名前がなく、`wall` カテゴリには名前があるためです。

### 多角形フットプリント {#polygon-footprints}

`size` と `footprint` のどちらか一方だけを指定します。`size` は既存の、中心を原点とする矩形形式です。`footprint` はエンティティのローカル座標系における、メートル単位の `[x, y]` 頂点の順序付きリストです。`at` がその形状をワールド内に配置・回転します。例:

```yaml
- id: triangular_obstacle
  category: wall
  at: [5.0, 6.0, 0.0]
  footprint: [[0.0, 0.0], [2.0, 0.0], [0.0, 3.0]]
  names: {}
```

多角形は、相異なる有限の数値頂点を3つ以上持ち、正の面積を持つ単純な外周で、穴がなく、反時計回り（CCW）である必要があります。末尾で最初の頂点を繰り返さないでください。ローダーは既存の `Entity` の契約に合わせて時計回りの入力を拒否し、有効な頂点の順番は変更しません。エクスポート時には中心を原点とする矩形を `size`、その他の有効な多角形を `footprint` として出力し、丸めやバウンディングボックスによる近似をせずに座標と順序を維持します。そのため plaza の噴水は多角形としてエクスポートされます。

[ブラウザーエディター](env-api.md#world-editor)では多角形の形式を保って移動・回転・拡縮・複製・保存できます。
幅と奥行きの変更は既存のローカル原点を中心に頂点を拡縮し、高さだけの変更では頂点を維持します。
箱はプレビュー用の近似で、検証には実際の多角形を使います。多角形の例から追加すると同じ幅・奥行きの矩形になり、
頂点を編集する UI はありません。

## 領域レコード {#region-records}

```yaml
- id: kitchen
  polygon: [[0.2, 14.4], [16.2, 14.4], [16.2, 20.8], [0.2, 20.8]]
  names: {en: kitchen, ja: 厨房}
```

`id` と `polygon`（`[x, y]` 頂点のリスト）は必須で、`names` の既定値は `{}` です。領域は指示生成器が名前で参照できるエリアであり、物体は配置しません。

## ドキュメントに含まれないもの {#what-a-document-does-not-hold}

- **ゴール。** 各 `landmark` エンティティに、ドキュメントの `robot_radius` を用いて `goal_in_front` が1つのゴールを配置します。その後ゲートが、開始位置から到達不能、ロボットのための余裕が不足、開始位置からの経路長が `MIN_START_GOAL_PATH_LENGTH` 未満のゴールを除外します。
- **`nav_graph_hint`。** ナビゲーショングラフは占有グリッドのスケルトングラフにフォールバックします。
- **`world_id`、`meta`、指示、シード。** 呼び出し側が `generate_from_document` にシードを渡し、それ以外はドキュメント読み込み時にゲートが割り当てます。読み込んだワールドの ID は `document-<seed>-<hash>` の形式です。

## 読み込み、検証、エラー {#loading-validation-and-errors}

`generate_from_document(document, seed)` はドキュメントをシードに依存しないレシピ `document` として登録し、`generate_world` を呼びます。他のレシピと同じゲートで、ワールド検証、到達不能ゴールの除外、指示生成、`choose_asset` を実行します。レイアウトは `seed` に依存せず、シードが選ぶのはメッシュのバリエーションと指示だけです。

- **未知のキー**は、トップレベル、エンティティ内、領域内、`flags` 内で `ValueError` になります。キーの誤記を黙って無視せず報告します。

    ```text
    ValueError: document: unknown key(s) ['spwan']; expected a subset of ['bounds', 'entities', 'instruction_target', 'lang', 'lidar_range_max', 'map_resolution', 'outdoor', 'regions', 'robot_radius', 'spawn']
    ```

- **必須キーの欠落**は、レコードとキーを示す `ValueError` になります。エンティティと領域は `id` で示し、`id` 自体が欠けている場合はリスト内の0始まりの位置で示します。

    ```text
    ValueError: document: missing required key(s) ['robot_radius']
    ValueError: entity #3: missing required key(s) ['id']
    ```

    未知のキーを先に確認するため、`robot_radus` のような必須キーの誤記は、欠落ではなく未知のキーとして報告します。

- **2つの数値のリストではない `size`**（`[width, depth]`。スカラーや `"12"` のような文字列も該当）は、エンティティを示す `ValueError` になります: `ValueError: entity 'wall_n': size must be [width, depth]`。
- **形状指定の欠落または競合**は `ValueError` になります。`size` と `footprint` の一方だけが必要です。
- **無効な多角形**は、フットプリントを示す `ValueError` になります。不正な頂点形式、数値でない座標、有限でない座標、重複頂点、退化・自己交差した外周、時計回りの順序をローダーが拒否します。スキーマが確認するのは配列構造と形状指定の排他性で、多角形の妥当性には実行時の読み込みが必要です。
- **カタログにない `category`** は `ValueError` になります。
- **無効な指示対象**（存在しない、またはランドマークでない ID）は、ドキュメント読み込み時に `ValueError` になります。そのゴールが除外されると、生成時に `instruction target <id> not reachable` を伴う `GenerationError` になります。到達可能でも一意に記述できない対象は `no unambiguous instruction` で失敗します。CLI とブラウザーエディターもこれらを報告し、黙って別のゴールを選びません。
- **ゲートが拒否するレイアウト**は、同じ試行を `MAX_ATTEMPTS` 回繰り返さずに `GenerationError` になります。ドキュメントは毎回同じワールドを構築するため、`generate_from_document` は `generate_world` に渡す前に、生のワールド（`build_document_world`）に `validate_world` を一度だけ実行し、その理由で例外を発生させます。同じ理由で全 `MAX_ATTEMPTS` 回失敗することはありません: `GenerationError: document seed=0 failed validation: spawn (13.0, 20.9) not in free space`。Python API、`pixi run world-document`、エディターは、拒否されたレイアウトをこのエラーで報告します。試行ごとに変化する指示の抽選だけは、引き続き再試行します。

## 制限 {#limits}

この形式は矩形のみの試作から始まり、現在はローカル座標の多角形にも対応しています。

- `size` は軸に平行で中心を原点とする矩形、`footprint` は単純な CCW 外周を定義します。どちらも `at` の yaw で回転します。エンティティのフットプリント内の穴には対応していません。
- `geom_overrides` または `z_offset` を持つエンティティのエクスポートは `ValueError` になります。
- ナビゲーショングラフのヒントと描画スタイルは引き続き含みません。往復変換で形状と占有情報を維持しても、同じナビゲーショングラフや装飾になる保証はありません。

## 使い方 {#usage}

レシピのワールドをエクスポートし、ゲートを通して変更なく復元できることを確認し、プレビューを `out/world_document/` に保存します。その後、編集したファイルから再生成します。

```bash
pixi run world-document -- --recipe restaurant --seed 0
pixi run world-document -- --document out/world_document/world_document.yaml
```

エージェントがドキュメントを編集する場合、`--json` を付けると標準出力に JSON オブジェクトをちょうど1つ出力します。

```bash
pixi run world-document -- --document out/world_document/world_document.yaml --json
```

結果には常に `ok`、`stage`、`errors`、`goals`、`instruction`、`world_id`、`preview` が含まれます。`stage` は最初に失敗した段階です。YAML 読み込み、未知・欠落キー、エンティティ ID の重複、正でないサイズは `schema`、生のレイアウトへの `validate_world` は `validation`、その後の `GenerationError`（曖昧な指示など）は `generation`、成功は `ok` です。失敗時はゼロでない終了コードを返します。構造の確認は、人が読む形式の CLI でも行います。

検証実行後の `goals` には、除外したものも含め、導出した**すべての**ゴールが `{"entity_id": "...", "pose": [x, y, yaw], "reachable": true}` の形で含まれます。到達可能性は生のワールドの検証結果から取得します。`preview` は PNG のパスです。検証前はこれらが `[]` と `null` になります。成功時は `instruction` に `en` と `ja` のテキスト、`world_id` に生成した ID を入れ、失敗時は両方とも `null` です。`errors` は失敗理由のリストで、成功時は空です。ゴールの除外だけでは失敗になりません。

`--json` には `--document` が必要です。エクスポートと往復変換の確認は、人が読む形式の出力を維持します。`--json` なしでは従来の出力形式を変えません。

プレビュー PNG は、フロアマップ上にエンティティ ID、導出したゴール、開始位置、検証エラーを示し、1 m 間隔の x/y 目盛りに合わせた薄いグリッド線を表示します。`--json` なしで、未知・欠落キー、無効な YAML、読み取り不能があると、前のプレビューを、タイトルにエラーを含む空の図で置き換えます。その場合もエラー終了します。プレビューは `<out>/world_document_preview.png` に保存します（`--out` の既定値は `out/world_document/`）。出力ディレクトリは書き込み可能である必要があります。

Python からドキュメントを読み込み、環境で使う例:

```python
from pathlib import Path

from waymark_sim.env.waymark_env import WaymarkEnv
from waymark_sim.gen.world_document import document_from_yaml, generate_from_document

document = document_from_yaml(Path("out/world_document/world_document.yaml").read_text())
world = generate_from_document(document, seed=0)
env = WaymarkEnv(world=world)
observation, info = env.reset(seed=0)
```

逆方向は `world_to_document(world)` の後に `document_to_yaml(...)` を使います。

### 最小のドキュメント {#a-minimal-document}

以下は restaurant のシード0のエクスポートから、壁1つと名前付きランドマーク2つに絞ったドキュメントです。このまま `generate_from_document` を通過し、`seed=0` では指示 *Navigate to the plating counter.* を生成します。

```yaml
bounds: [0.0, 0.0, 26.0, 21.0]
spawn: [24.0, 3.55, -0.25]
robot_radius: 0.3
map_resolution: 0.05
lang: en
regions:
- id: kitchen
  polygon: [[0.2, 14.4], [16.2, 14.4], [16.2, 20.8], [0.2, 20.8]]
  names: {en: kitchen, ja: 厨房}
entities:
- id: wall_w
  category: wall
  at: [0.1, 10.5, 0.0]
  size: [0.2, 20.6]
  names: {}
- id: kitchen_prep_1
  category: service_counter
  at: [12.2, 18.1, -1.5707963267948966]
  size: [0.8, 4.0]
  names: {en: plating counter, ja: 盛り付け台}
  semantics: {use: prep}
- id: table_0_0
  category: dining_table
  at: [3.28, 5.9, 0.0]
  size: [1.0, 1.2]
  names: {en: corner table for two, ja: 隅の2人席}
  semantics: {section: corner, seats: '2'}
```
