# ナナカファーム 農業記録システム — Claude Code コンテキスト

このファイルはClaude Codeが自動的に読み込むプロジェクト設定です。
以下の内容を前提として開発を続けてください。

---

## オーナー情報

- 名前：古閑 弘晃（こが ひろあき）/ hiroakikody
- 農場：ナナカファーム（熊本県・個人経営）
- 主要作物：クレソン（2圃場）、米、小ねぎ（予定）
- 兼業：大学院生（GNN・形式手法・バイオインフォマティクス研究）
- Zennブロガー：https://zenn.dev/hiroakikody

---

## プロジェクト概要

農作業記録のデジタル化システム。手帳の記録をNeo4j知識グラフで管理・分析する。

### 正しいデータフロー（必ず守ること）

```
Web UI（入力）
    ↓ ☁ Gistに保存（毎日・1クリック）
GitHub Gist（クラウドバックアップ）
    ↓ --import-gist または --today
Neo4j（Single Source of Truth・分析）
    ↓ --report-weekly / --visualize
Notion（週報・共有） / Google Driveフォルダ（日報・長期保存）
```

**重要：Neo4jがSingle Source of Truth。Notionはデータ保存先ではなく出力先。**

---

## ファイル構成

```
nanaka_farm_log/              ← このフォルダ = プロジェクトルート
├── CLAUDE.md                 ← このファイル（Claude Code用コンテキスト）
├── .env                      ← 環境変数（Git管理対象外）
├── .gitignore
├── nanaka_farm_log.html      ← 農作業記録 入力UI（メイン）
├── nanaka_farm_harvest.html  ← 収穫記録 入力UI
├── nanaka_farm_lots.html     ← 栽培ロットビューア（参照のみ）
├── nanaka_farm_pipeline.py   ← メインパイプライン（63KB）
├── README.md
├── reports/                  ← 日報HTML（Google Drive同期・長期保存）
│   └── nanaka_daily_YYYY-MM-DD.html
├── backup/                   ← Gist自動DLのJSONバックアップ
└── archive/                  ← 旧バージョン（削除せず保管）
```

---

## pipeline.py コマンド体系（確定版）

```bash
# 日次（作業後・任意）
python nanaka_farm_pipeline.py --today
# → 今日分Gistインポート + 日報HTML → reports/フォルダに保存

# 週次インポート（週末・必須）
python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27
python nanaka_farm_pipeline.py --import-gist --from DATE --to DATE --dry-run

# 日報生成（指定日）
python nanaka_farm_pipeline.py --report-daily 2026-03-27

# 週報生成 → Notion
python nanaka_farm_pipeline.py --report-weekly --from 2026-03-21 --to 2026-03-27

# 可視化HTML（ガントチャート＋後工程比率グラフ）
python nanaka_farm_pipeline.py --visualize --from 2026-03-21 --to 2026-03-27

# 旧フロー（非推奨・互換性のため残存）
python nanaka_farm_pipeline.py --import sessions.json
python nanaka_farm_pipeline.py --setup
python nanaka_farm_pipeline.py --export-neo4j output.cypher
```

---

## 環境変数（.env）

```
GIST_TOKEN=ghp_xxxx               # GitHub PAT（gistスコープ）
GIST_ID=651c10b2d472232490675b1f9e2276b7
GIST_ID_HARVEST=651c10b2d472232490675b1f9e2276b7
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=xxxx
NOTION_TOKEN=xxxx
NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
REPORT_OUTPUT_DIR=C:\Users\Public\Documents\google drive desktop\nanaka_farm_log\reports
```

---

## Neo4j データベース（DB名：neo4j）

### 現在のデータ量（2026-03-31時点）
- WorkSession：78件（2026-03-21〜03-27）
- HarvestRecord：2件（2026-03-28・03-29）
- CropLot：7件（2026年プランB）

### スキーマ（WorkSession中心）

```cypher
(WorkSession)
  .id            // UNIQUE制約あり（例: "2026-03-21_07:30_ひろあき"）
  .date          // "YYYY-MM-DD"（String型）
  .startTime     // "HH:MM"（String型）
  .endTime       // "HH:MM"（String型）
  .durationMin   // 分（Integer）
  .task          // 作業内容（後述のTaskTypeと対応）
  .field         // 圃場名
  .worker        // 作業者名
  .crop          // 作物名
  .notes         // メモ（自由記述）

(WorkSession)-[:ON_DATE]   ->(Date)
(WorkSession)-[:TASK_TYPE] ->(TaskType)-[:MAPS_TO_CAVOC]->(WorkType)
(WorkSession)-[:IN_FIELD]  ->(Field)
(WorkSession)-[:BY_WORKER] ->(Worker)
(WorkSession)-[:MEASURED_AS]->(HarvestRecord)

(HarvestRecord)
  .id, .date, .field, .lot_id
  .harvest_time, .primary_worker, .sub_workers
  .cases, .harvest_kg, .product_kg, .discard_cases, .notes

(CropLot)-[:IN_FIELD]->(Fude)
(CropLot)-[:FOLLOWED_BY]->(CropLot)
```

### UNIQUE制約（必須・pipeline起動時に自動設定）
```cypher
WorkSession.id, HarvestRecord.id, Date.date,
TaskType.name, Field.name, Worker.name
```

### HarvestRecord JOINキー
```
date + harvest_time + primary_worker
```

---

## CAVOCオントロジーマッピング（確定済み）

TaskType → WorkType（MAPS_TO_CAVOC）のマッピング一覧：

| TaskType | CAVOC ID | CAVOC名 |
|---|---|---|
| 収穫 | cavoc#Harvesting | Harvesting Work |
| 農薬散布 | cavoc#PestControl | Pesticide Application |
| 施肥 | cavoc#Fertilization | Fertilization Work |
| 播種 | cavoc#Seeding | Seeding Work |
| 水管理 | cavoc#Irrigation | Irrigation Work |
| 調整 | A310 | 出荷調製作業 |
| 調整準備 | A320 | 収穫物茎葉切除（cut作業） |
| 洗浄 | A319 | 収穫物水洗い |
| 袋詰め | A353 | 梱包 |
| 配送・出荷準備 | A480 | 出荷作業 |
| 事務作業・資材購入 | A456 | 経営管理作業 |
| 見回り | Inspection | 独自WorkType |
| 休憩・昼食・移動・その他 | なし | 農業作業外 |

**1年後（2027年初）にCAVOCマッピング見直し予定。**

---

## 圃場名マスタ

- クレソン圃場A（成道寺谷）/ クレソン圃場B（お手水）
- 成道寺谷１〜８、あなじぞう_01/02/15、おちょうず_01/02/03/04
- きたじま_05/06、ながまち_10/11/12、くぼ_17/18
- はたのはらハウス_16、農機具小屋、事務所、直売所、圃場外

---

## 2026年栽培ロット（CropLot）

| ロットID | 作物 | 場所 | 収穫期間 | 状況 |
|---|---|---|---|---|
| LOT-2026-KURESON-KM-01 | クレソン | 熊本市 | 12/1〜4/30 | 栽培中 |
| LOT-2026-KURESON-KJ-01 | クレソン | 久住 | 5/30〜12/30 | 育苗中 |
| LOT-2026-KONEGI-KM-01 | 小ねぎ | 熊本市 10a畑 | 5/15〜7/30 | 予定 |
| LOT-2026-KABOCHA-KM-01 | かぼちゃ等 | 熊本市クレソン跡 | 8/1〜10/31 | 予定 |
| LOT-2026-SUIZENJI-KJ-01 | 水前寺菜 | 久住特殊水田 | 6/1〜9/30 | 予定 |
| LOT-2026-KUUSINSAI-KJ-01 | 空芯菜 | 久住特殊水田 | 6/1〜9/30 | 予定 |
| LOT-2026-NEGINAE-KM-01 | ねぎ苗 | 熊本市10a畑後作 | 9/15〜10/30 | 予定 |

---

## 要求工学の実施履歴（--import-gist 実装時）

①シナリオ分析 → ②要求抽出（FR-01〜09/NFR-01〜05）→ ③KAOS → ④Alloy検証 → ⑤実装

### Alloy検証で発見した設計上の知見
- **AF-01**：GistのJSONに重複idがあっても許容（MERGEで吸収）。エラーにしない。
- **AF-02**：UNIQUE制約（FR-07）はfact（公理）として最初に実行必須。
- **AF-03**：JOINキー整合性・欠損検出ロジックは健全（反例なし）。

---

## 重要な設計決定事項

1. **MERGEで冪等性を保証**：同じコマンドを何度実行しても重複しない
2. **Gist重複idは許容**：エラーではなくWARNINGとして処理継続
3. **日報はインシデント振り返り用途**：Google Drive同期フォルダに長期保存
4. **週報はNotion**：共有・閲覧用
5. **Notionへの画像アップロードAPIは非対応**：スクリーンショットで手動貼り付け
6. **WorkSessionとWorkInstanceは別ノード**：後者は旧システム（米作業等）の記録

---

## 作業者マスタ

- ひろあき（主）
- ゆかり（補助・週2〜3日）
- 複数の場合：「ひろあき、ゆかり」と記録

---

## 後工程分析の定義

```
後工程 = 調整・調整準備・洗浄・袋詰め・収穫準備・出荷準備
後工程比率 = 後工程時間 ÷ 収穫時間
目標比率 = 3倍以下（工程改善後の水準）
警戒ライン = 5倍以上
上限 = 8倍（一人体制の天井・3/21・3/22の実測値）
```

---

## Git運用ルール

```bash
# 機能追加
git commit -m "feat: 機能名"

# バグ修正
git commit -m "fix: 修正内容"

# リファクタリング
git commit -m "refactor: 内容"

# ドキュメント
git commit -m "docs: 内容"
```

**.envは絶対にコミットしない**（.gitignoreで除外済み）

---

## 今後の実装予定（PENDING）

- [ ] 収穫ロット写真記録システム（デジカメJPEG → HarvestRecordにfile_pathで紐付け）
- [ ] WorkSessionとHarvestRecordのJOINクエリ自動化
- [ ] 農薬在庫DB・肥料在庫DB設計
- [ ] 5年分の手帳データ遡及入力
- [ ] 1年後（2027年初）CAVOCマッピング見直し

## 完了済み（COMPLETED）

- [x] nanaka_farm_log.html（並列表示・自動保存・Gist保存）
- [x] nanaka_farm_harvest.html（ロット自動推定・JOIN KEY）
- [x] nanaka_farm_lots.html
- [x] pipeline.py（--import-gist・--today・--report-daily・--report-weekly・--report-monthly・--visualize）
- [x] Neo4j WorkSession 78件・HarvestRecord 2件・CropLot 7件
- [x] CAVOCオントロジーマッピング（TaskType 19件中16件接続）
- [x] 要求工学（KAOS・Alloy）実施
- [x] Git init・初回コミット
- [x] ファイル整理（reports/backup/archive/）
- [x] .env REPORT_OUTPUT_DIR設定

---

## 開発上の注意点

- ひろあきは**過剰設計の傾向**があるため、シンプルな解決策を優先して提案する
- コードを変更したら必ず**git commitを提案**する
- **日本語で会話**する
- 要求工学（KAOS・Alloy）は複雑な外部システム連携がある場合のみ適用し、
  単純な機能追加には適用しない
