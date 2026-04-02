# ナナカファーム 農業記録システム README

**最終更新：2026-03-30**

---

## システムの全体像

```
【毎日】入力後に1クリック
  nanaka_farm_log.html      ─┐
  nanaka_farm_harvest.html  ─┴─→ ☁ Gistに保存
                                      ↓
                              GitHub Gist（クラウドバックアップ）
                                      ↓
【週末】コマンド1本              --import-gist
                                      ↓
                              Neo4j（Single Source of Truth・分析）
                                      ↓
【随時】手動でNotionに貼り付け    Notion（閲覧・共有）
```

**Neo4jがデータの唯一の正確な源（Single Source of Truth）です。**
Notionは分析結果を人が読むための出力先であり、データの保存先ではありません。

---

## ファイル構成

```
nanaka_farm_log.html        農作業記録 入力UI（メイン）
nanaka_farm_harvest.html    収穫記録 入力UI（サブ）
nanaka_farm_lots.html       栽培ロット確認ビューア（参照のみ）
nanaka_farm_pipeline.py     Gist → Neo4j 連携スクリプト
.env                        環境変数（要作成）
README.md                   このファイル
```

---

## 各ファイルの役割

| ファイル | 記録する内容 | JOINキー |
|---|---|---|
| nanaka_farm_log | いつ・何を・どこで・誰が（作業） | date + startTime + worker |
| nanaka_farm_harvest | 収穫量・製品量・歩留まり（計測値） | date + harvest_time + primary_worker |
| nanaka_farm_lots | 栽培ロット確認（参照のみ・編集不可） | lot_id |

---

## nanaka_farm_log.html — 農作業記録

### 起動
ファイルをダブルクリック → ブラウザで開く。サーバー不要。

### 基本操作

**日付の移動**
- ヘッダーの `←` `→` ボタンで前後の日に移動
- `Ctrl+←` / `Ctrl+→`（Mac は `Cmd`）でキーボード操作

**作業セッションの追加**
1. タイムライン（左側）の時間スロットをクリック → 開始時刻が自動セット
2. 右パネルで各フィールドを入力
3. `＋ 追加`（または `Ctrl+Enter`）で保存

**作業セッションの編集**
- タイムライン上のブロックをクリック → フォームに読み込み
- 変更後 `✎ 更新` で保存 / `取消` で中断

### 入力フィールド

| フィールド | 内容 | 備考 |
|---|---|---|
| 開始・終了 | 30分刻み（5:00〜21:00） | タイムラインクリックで自動セット |
| 作業内容 | グループ別セレクト | 後述 |
| 場所 | チェックボックスで絞り込み後に選択 | 自由入力不可 |
| 作物 | テキスト入力 | 水田・クレソン圃場は自動補完 |
| 作業者 | datalist から選択 | ひろあき / ゆかり / ひろあき、ゆかり / その他 |
| メモ | 自由記述 | 収穫量・農薬名・特記事項など |

### 入力規則（データ品質のために必ず守ること）

| 項目 | ルール |
|---|---|
| 作業者名 | datalistの候補から選ぶ。複数人は「ひろあき、ゆかり」 |
| 圃場名 | セレクトボックスから選ぶ（自由入力しない） |

### 作業内容グループ

- **栽培管理**：見回り・観察・水管理・除草剤散布・草刈り・中耕・施肥・農薬散布
- **定植・播種**：田植え・定植・播種
- **収穫・出荷調整**：収穫・稲刈り・調整・洗浄・袋詰め・荷造り・箱詰め
- **機械・設備**：機械整備
- **出荷・販売**：出荷・直売・配送
- **事務・管理**：資料準備・資材購入・ミーティング・会議・打ち合わせ・事務作業
- **準備・段取り**：収穫準備・調整準備・出荷準備 など
- **休憩・移動**：休憩・昼食・移動

### 場所の絞り込みチェックボックス

| チェック | 表示される圃場 |
|---|---|
| 水田 | 成道寺谷１〜８・あなじぞう・おちょうず・きたじま・ながまち・くぼ |
| クレソン畑 | クレソン圃場A（成道寺谷）・クレソン圃場B（お手水） |
| 畑 | おちょうず_04 |
| ハウス | はたのはらハウス_16 |
| その他 | 農機具小屋・事務所・直売所・圃場外 |

### エクスポート・保存

| 操作 | 動作 |
|---|---|
| ☁ Gistに保存 | 全データをGitHub Gistにアップロード ← **毎日実行** |
| ⬇ DL（期間） | 開始日〜終了日のJSONをローカルに保存 |
| ⬇ DL（全期間） | 全データをJSONでローカルに保存 |

**自動保存：** 起動後30分ごとに `nanaka_farm_auto_YYYY-MM-DD.json` が自動ダウンロードされます。

### キーボードショートカット

| ショートカット | 動作 |
|---|---|
| `Ctrl/Cmd + ←` | 前日へ |
| `Ctrl/Cmd + →` | 翌日へ |
| `Ctrl/Cmd + Enter` | 追加 |

---

## nanaka_farm_harvest.html — 収穫記録

### 起動
ファイルをダブルクリック → ブラウザで開く。サーバー不要。

### 基本操作

1. 日付・圃場を選択するとロットIDが自動推定される
2. 収穫後に `cases`（ケース数）と `harvest_kg`（収穫重量）を入力
3. 調整完了後に `product_kg`（製品量）を追記
4. `＋ 記録を追加` で保存
5. **`☁ Gistに保存` を押す ← 毎回必ず実行**

**記録の編集：** カードをクリック → フォームに読み込み → `✎ 更新`

### 入力フィールド

| フィールド | 内容 | 備考 |
|---|---|---|
| 日付 | 収穫日 | 今日が自動セット |
| 圃場 | 収穫した圃場 | 選択するとロットを自動推定 |
| 収穫開始時刻 | 30分刻み | Neo4j JOINキー① |
| 主作業者 | ひろあき / ゆかり / その他 | Neo4j JOINキー② |
| 追加作業者 | 複数人の場合（任意） | |
| ロットID | 自動推定 → 手動変更可 | CropLotとの紐付け |
| 収穫ケース数 | 整数 | |
| 収穫重量 kg | 現場で計量 | 必須 |
| 製品量 kg | 調整後に計量 | 後から追記でも可 |
| 廃棄ケース数 | 任意・目視カウント | |
| メモ | 自由記述 | |

### 算出値（自動計算・Neo4jクエリで算出）

| 項目 | 計算式 |
|---|---|
| 廃棄量（推計）kg | harvest_kg − product_kg |
| 歩留まり率 % | product_kg ÷ harvest_kg × 100 |
| kg/ケース | harvest_kg ÷ cases |

### Neo4j JOINキー

nanaka_farm_logのWorkSessionと照合するためのキーです。

```
JOIN KEY = date + harvest_time + primary_worker
```

---

## nanaka_farm_lots.html — 栽培ロットビューア

参照のみ。編集はNeo4j Desktop上で行い、Claudeに再生成を依頼してください。

### 2026年登録済みロット

| ロットID（短縮） | 作物 | 場所 | 収穫期間 |
|---|---|---|---|
| KURESON-KM-01 | クレソン | 熊本市 | 12/1〜4/30 |
| KURESON-KJ-01 | クレソン | 久住 | 5/30〜12/30 |
| KONEGI-KM-01 | 小ねぎ | 熊本市 10a畑 | 5/15〜7/30 |
| KABOCHA-KM-01 | かぼちゃ等 | 熊本市 クレソン跡 | 8/1〜10/31 |
| SUIZENJI-KJ-01 | 水前寺菜 | 久住 特殊水田 | 6/1〜9/30 |
| KUUSINSAI-KJ-01 | 空芯菜 | 久住 特殊水田 | 6/1〜9/30 |
| NEGINAE-KM-01 | ねぎ苗 | 熊本市 10a畑（後作） | 9/15〜10/30 |

---

## nanaka_farm_pipeline.py — Gist → Neo4j パイプライン

### セットアップ（初回のみ）

```bash
pip install requests python-dotenv neo4j
```

`.env` ファイルを以下の内容で作成してください。

```
# GitHub Gist（必須）
GIST_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
GIST_ID=651c10b2d472232490675b1f9e2276b7
GIST_ID_HARVEST=651c10b2d472232490675b1f9e2276b7   # 同じGistでも可

# Neo4j（必須）
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password

# Notion（手動で貼り付ける場合は不要）
NOTION_TOKEN=secret_xxxx
NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
```

## pipeline.py コマンド体系

```bash
# 【日次】作業後・任意（今日分Gistインポート + 日報HTML生成）
python nanaka_farm_pipeline.py --today

# 【週次】週末・必須（Gistから期間を指定してインポート）
python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27
python nanaka_farm_pipeline.py --import-gist --from DATE --to DATE --dry-run

# 【レポート生成】インポート後に実行
python nanaka_farm_pipeline.py --report-daily 2026-03-27      # 日報HTML
python nanaka_farm_pipeline.py --report-weekly --from 2026-03-21 --to 2026-03-27    # 週報Notion
python nanaka_farm_pipeline.py --report-monthly --year 2026 --month 3              # 月報Notion
python nanaka_farm_pipeline.py --visualize --from 2026-03-21 --to 2026-03-27       # ガントチャート
```

---

### データインポート

**--import-gist：GitHub Gist → Neo4j 直接インポート。週次自動化の核心です。**

```bash
# まずdry-runで確認
python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27 --dry-run

# 問題なければ本番実行
python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27
```

実行すると以下のステップが順番に走ります。

```
Step 0: UNIQUE制約確認・設定（最初に必ず実行）
Step 1: GitHub GistからJSONを取得
Step 2: 指定期間のレコードをフィルタ
Step 3: 欠損日チェック（Gist保存忘れの警告）
Step 4: WorkSessionノードをNeo4jにMERGE
Step 5: HarvestRecordノードをNeo4jにMERGEしJOIN照合
```

**冪等性：** 同じコマンドを何度実行しても重複しません（MERGE文で保証）。

---

### 日報生成（--report-daily）

指定した日の作業記録をHTML形式で出力します。インシデント振り返りに使用。

```bash
python nanaka_farm_pipeline.py --report-daily 2026-03-27
```

**出力先：** `reports/nanaka_daily_YYYY-MM-DD.html`

**内容：**
- 当日の作業セッション一覧（タイムライン表示）
- 収穫記録がある場合は収穫データも表示
- Google Drive同期フォルダに自動保存（長期保存用）

**日次ショートカット：**
```bash
python nanaka_farm_pipeline.py --today
```
今日分のGistインポート＋日報HTML生成をまとめて実行。

---

### 週報生成（--report-weekly）

1週間の作業記録を集計し、Notionページとして出力します。

```bash
python nanaka_farm_pipeline.py --report-weekly --from 2026-03-21 --to 2026-03-27
```

**出力先：** Notion（`NOTION_PARENT_PAGE_ID`の配下に自動作成）

**内容：**
- 期間内の作業時間集計（日別・作業別）
- 作業者別の実働時間
- 収穫データのサマリー（収穫量・歩留まり）
- 後工程比率（ボトルネック分析）
- 輪作計画と栽培ロットの進捗

**出力形式：** NotionページURLがコンソールに表示されるので、ブラウザで開いて確認。

---

### 月報生成（--report-monthly）

1ヶ月の作業記録を集計し、Notionページとして出力します。

```bash
python nanaka_farm_pipeline.py --report-monthly --year 2026 --month 3
```

**出力先：** Notion（`NOTION_PARENT_PAGE_ID`の配下に自動作成）

**内容：**
- 月間作業時間の推移
- 作業内容別の集計（栽培管理・収穫調整・事務など）
- 圃場別の作業時間
- 収穫データの月間サマリー
- 作業者別の集計

---

### 可視化（--visualize）

ガントチャートと後工程比率グラフを含むHTMLレポートを生成します。

```bash
python nanaka_farm_pipeline.py --visualize --from 2026-03-21 --to 2026-03-27
```

**出力先：** `reports/nanaka_visualize_YYYY-MM-DD_to_YYYY-MM-DD.html`

**内容：**
- ガントチャート（日別・作業内容別のタイムライン）
- 後工程比率グラフ（収穫時間に対する後工程時間の比）
- 作業時間分布の可視化

### exit コード

| コード | 意味 |
|---|---|
| 0 | 正常終了 |
| 1 | Gist取得失敗（認証エラー・ネットワークエラー） |
| 2 | Neo4j接続失敗（Neo4j Desktopで起動を確認） |
| 3 | .env設定不備（GIST_TOKEN / GIST_IDなど） |

---

## Neo4j グラフスキーマ

```
(WorkSession)
  -[:ON_DATE]->    (Date)
  -[:TASK_TYPE]->  (TaskType)
  -[:IN_FIELD]->   (Field)
  -[:BY_WORKER]->  (Worker)
  -[:MEASURED_AS]-> (HarvestRecord)

(HarvestRecord)
  -[:PART_OF_LOT]-> (CropLot)

(CropLot)
  -[:IN_FIELD]->    (Fude)
  -[:FOLLOWED_BY]-> (CropLot)
```

### よく使う分析クエリ

**日別の実働時間**
```cypher
MATCH (ws:WorkSession)
WHERE ws.date >= '2026-03-21' AND ws.date <= '2026-03-27'
WITH ws.date AS date,
     sum(ws.durationMin) AS totalMin,
     sum(CASE WHEN ws.task IN ['休憩','昼食','移動']
         THEN ws.durationMin ELSE 0 END) AS breakMin
RETURN date, totalMin, totalMin - breakMin AS workMin
ORDER BY date
```

**後工程比率（ボトルネック分析）**
```cypher
MATCH (ws:WorkSession)
WHERE ws.date >= '2026-03-21' AND ws.date <= '2026-03-27'
WITH ws.date AS date,
     sum(CASE WHEN ws.task = '収穫' THEN ws.durationMin ELSE 0 END) AS harvestMin,
     sum(CASE WHEN ws.task IN ['調整','調整準備','洗浄','袋詰め']
         THEN ws.durationMin ELSE 0 END) AS postMin
RETURN date, harvestMin, postMin,
       CASE WHEN harvestMin > 0
            THEN round(toFloat(postMin)/harvestMin * 10)/10
            ELSE null END AS ratio
ORDER BY date
```

**歩留まり率の時系列**
```cypher
MATCH (h:HarvestRecord)
WHERE h.harvest_kg > 0 AND h.product_kg IS NOT NULL
RETURN h.date, h.field,
       round(h.product_kg / h.harvest_kg * 100 * 10)/10 AS yield_pct
ORDER BY h.date
```

**WorkSession と HarvestRecord の JOIN**
```cypher
MATCH (ws:WorkSession {task:"収穫"})
MATCH (h:HarvestRecord)
WHERE ws.date = h.date
  AND ws.startTime = h.harvest_time
  AND ws.worker CONTAINS h.primary_worker
MERGE (ws)-[:MEASURED_AS]->(h)
```

**農薬散布後N日の歩留まり変化**
```cypher
MATCH (ws:WorkSession {task:"農薬散布"})
MATCH (h:HarvestRecord)
WHERE h.date > ws.date AND h.field CONTAINS 'クレソン'
WITH duration.inDays(date(ws.date), date(h.date)).days AS days_after,
     h.product_kg, h.harvest_kg
WHERE days_after <= 14
RETURN days_after,
       avg(h.product_kg / h.harvest_kg * 100) AS avg_yield_pct,
       count(h) AS records
ORDER BY days_after
```

---

## 推奨運用フロー

```
【毎日】
  nanaka_farm_log.html で作業記録を入力
  nanaka_farm_harvest.html で収穫記録を入力（収穫した日のみ）
  ☁ Gistに保存（両アプリ・必ず実行）

【週末】
  # 1. GistからNeo4jにインポート
  python nanaka_farm_pipeline.py --import-gist --from YYYY-MM-DD --to YYYY-MM-DD

  # 2. 週報をNotionに生成
  python nanaka_farm_pipeline.py --report-weekly --from YYYY-MM-DD --to YYYY-MM-DD

  # 3. （オプション）可視化HTMLを生成
  python nanaka_farm_pipeline.py --visualize --from YYYY-MM-DD --to YYYY-MM-DD

【月末】
  # 月報をNotionに生成
  python nanaka_farm_pipeline.py --report-monthly --year YYYY --month M

【随時】
  Neo4j Desktop で分析クエリを実行
  結果をNotionやスクリーンショットで共有（手動）
```

---

## バックアップ体制

```
localStorage（リアルタイム）
    ↓ 30分ごと自動DL
ローカルフォルダ（PC内）
    ↓ ☁ ボタンで手動（毎日）
GitHub Gist（クラウド）
    ↓ --import-gist（週末・コマンド1本）
Neo4j（分析・知識グラフ・Single Source of Truth）
    ↓ 手動でスクショ・コピー
Notion（閲覧・共有）
```

---

## よくある質問

**Q. Neo4jが起動していないと言われる**
Neo4j Desktop を開いてDBを「Start」してから再実行してください。
エラーメッセージに接続先（bolt://localhost:7687）が表示されます。

**Q. Gist保存を忘れた日があった**
`--import-gist` 実行時に欠損日が警告表示されます。処理は継続します。
手帳を見て後から `nanaka_farm_log.html` で遡入力 → 再度Gist保存してから再実行で解決します。

**Q. 同じ期間を2回インポートしてしまった**
問題ありません。MERGE文で冪等性が保証されているので重複しません。

**Q. 圃場名や作業内容の選択肢を追加したい**
Claudeに「○○という圃場（または作業）を追加して」と依頼してください。

**Q. ロットIDが自動推定されない**
収穫期間外または未登録圃場の場合は手動で選択してください。
新ロットの追加はClaude + Neo4j MCPで対応できます。

---

*ナナカファーム 農業記録システム / 2026-03-30*
