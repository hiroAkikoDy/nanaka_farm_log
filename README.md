# ナナカファーム 農業記録システム README

**最終更新：2026-04-02**

---

## ⚡ クイックスタート — 毎日・毎週やること

### 📅 毎日（作業後）

```
① nanaka_farm_log.html をブラウザで開いて作業を入力
② 収穫した日は nanaka_farm_harvest.html にも入力
③ 両アプリで「☁ Gistに保存」ボタンを押す  ← 必ず！
```

作業記録を入力したらすぐ日報を確認したい場合：

```powershell
python nanaka_farm_pipeline.py --today
```

→ 今日分をGistから取り込み＋日報HTMLを自動生成  
→ 保存先：`reports\nanaka_daily_YYYY-MM-DD.html`（Google Drive同期）

---

### 📆 毎週末（土日）

**ステップ1：先週分をNeo4jに取り込む**

```powershell
python nanaka_farm_pipeline.py --import-gist --from 2026-03-28 --to 2026-04-03
```

↑ 日付は先週の月曜〜日曜に変える

**ステップ2：週報をNotionに生成する**

```powershell
python nanaka_farm_pipeline.py --report-weekly --from 2026-03-28 --to 2026-04-03
```

→ Notionに週報ページが自動作成される

**ステップ3：（任意）可視化グラフを生成する**

```powershell
python nanaka_farm_pipeline.py --visualize --from 2026-03-28 --to 2026-04-03
```

→ 保存先：`reports\nanaka_viz_YYYY-MM-DD_YYYY-MM-DD.html`

---

### 📄 日報を指定日で作りたいとき

```powershell
python nanaka_farm_pipeline.py --report-daily 2026-03-27
```

→ 保存先：`reports\nanaka_daily_2026-03-27.html`  
→ 用途：インシデント振り返り・農薬散布記録の確認

---

### 🔍 動作確認したいとき（書き込みなし）

```powershell
python nanaka_farm_pipeline.py --import-gist --from 2026-03-28 --to 2026-04-03 --dry-run
```

→ Neo4jへの書き込みを行わずGistからのデータ取得・件数確認だけ実行

---

### 📊 コマンド早見表

| コマンド | タイミング | 何をするか | 出力先 |
|---|---|---|---|
| `--today` | 毎日（任意） | 今日分取込 + 日報生成 | `reports/` フォルダ |
| `--import-gist` | 毎週末（必須） | GistからNeo4jに取込 | Neo4j DB |
| `--report-daily DATE` | 随時 | 指定日の日報HTML | `reports/` フォルダ |
| `--report-weekly` | 毎週末 | 週報生成 | Notion |
| `--visualize` | 毎週末（任意） | ガントチャート＋比率グラフ | `reports/` フォルダ |

---

### ⚠ よくあるエラー

| エラー | 原因 | 対処 |
|---|---|---|
| `Neo4jに接続できません` | Neo4j Desktopが停止中 | Neo4j DesktopでDBを「Start」してから再実行 |
| `GIST_TOKENが設定されていません` | .envファイルの設定漏れ | `.env` を確認 |
| `期間内にデータがありません` | Gist保存忘れ or 日付ミス | `--dry-run` で件数確認 |
| 同じ期間を2回実行してしまった | — | 問題なし（重複しない） |

---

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
reports/                    日報・可視化HTML（Google Drive同期）
backup/                     Gist自動DLのJSONバックアップ
archive/                    旧バージョン保管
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
| メモの小区画記録 | 「谷7」「谷１」など統一した書き方で記録する |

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
pip install requests python-dotenv neo4j plotly
```

`.env` ファイルを以下の内容で作成してください。

```
# GitHub Gist（必須）
GIST_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
GIST_ID=651c10b2d472232490675b1f9e2276b7
GIST_ID_HARVEST=651c10b2d472232490675b1f9e2276b7

# Neo4j（必須）
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password

# 日報保存先（Google Drive同期フォルダ）
REPORT_OUTPUT_DIR=C:\Users\Public\Documents\google drive desktop\nanaka_farm_log\reports

# Notion（週報生成用）
NOTION_TOKEN=secret_xxxx
NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
```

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

**圃場別・農薬散布/施肥の経過日数チェック**
```cypher
MATCH (ws:WorkSession)
WHERE ws.task IN ['農薬散布', '施肥']
  AND ws.field CONTAINS 'クレソン'
WITH ws.field AS 圃場, ws.task AS 作業種別, max(ws.date) AS 最終実施日
WITH 圃場, 作業種別, 最終実施日,
     duration.inDays(date(最終実施日), date()).days AS 経過日数
RETURN 圃場, 作業種別, 最終実施日, 経過日数,
       CASE
         WHEN 経過日数 >= 14 THEN '⚠ 要対応（' + toString(経過日数) + '日経過）'
         WHEN 経過日数 >= 7  THEN '△ 注意（' + toString(経過日数) + '日経過）'
         ELSE '✅ 正常（' + toString(経過日数) + '日経過）'
       END AS 状態
ORDER BY 経過日数 DESC
```

**歩留まり率の時系列**
```cypher
MATCH (h:HarvestRecord)
WHERE h.harvest_kg > 0 AND h.product_kg IS NOT NULL
RETURN h.date, h.field,
       round(h.product_kg / h.harvest_kg * 100 * 10)/10 AS yield_pct
ORDER BY h.date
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
    ↓ --report-weekly / --report-daily
Notion（週報・共有）/ Google Drive reports/フォルダ（日報・長期保存）
```

---

## よくある質問

**Q. Neo4jが起動していないと言われる**
Neo4j Desktop を開いてDBを「Start」してから再実行してください。

**Q. Gist保存を忘れた日があった**
`--import-gist` 実行時に欠損日が警告表示されます。処理は継続します。
手帳を見て後から遡入力 → Gist保存 → 再実行で解決します。

**Q. 同じ期間を2回インポートしてしまった**
問題ありません。MERGE文で冪等性が保証されているので重複しません。

**Q. 圃場名や作業内容の選択肢を追加したい**
Claudeに「○○という圃場（または作業）を追加して」と依頼してください。

**Q. ロットIDが自動推定されない**
収穫期間外または未登録圃場の場合は手動で選択してください。

---

*ナナカファーム 農業記録システム / 2026-04-02*
