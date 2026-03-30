# ナナカファーム 農作業記録システム README

**構成ファイル一覧**

| ファイル | 役割 |
|---|---|
| `nanaka_farm_log.html` | 毎日の作業記録入力UI |
| `nanaka_farm_lots.html` | 栽培ロット（作付け計画）確認ビューア |
| `nanaka_farm_pipeline.py` | JSON → Notion → Neo4j 変換・送信スクリプト |
| `.env.example` | 環境変数テンプレート |

---

## nanaka_farm_log.html — 作業記録入力UI

### 起動方法
ファイルをダブルクリックしてブラウザで開く。サーバー不要。

### 基本的な使い方

**1. 日付の移動**
- 画面上部の `←` `→` ボタン、またはカレンダーアイコンで日付を変更
- `Ctrl+←` / `Ctrl+→`（Macは `Cmd+←` / `Cmd+→`）でキーボード移動も可能

**2. 作業の追加**
- タイムライン（左側）のスロットをクリック → 開始時刻が自動セットされる
- 右側パネルで終了時刻・作業内容・場所・作物・作業者・メモを入力
- `＋ 追加` ボタン（または `Ctrl+Enter`）で記録

**3. 作業の編集**
- タイムライン上のブロックをクリック → フォームに読み込まれる（ブロックは消えない）
- 内容を変更して `✎ 更新` を押すと保存
- 編集を中断する場合は `取消` ボタン

**4. 作業の削除**
- 右側のセッション一覧の `✕` ボタン

### 入力フィールド詳細

| フィールド | 内容 |
|---|---|
| 開始・終了 | 30分刻みで選択（5:00〜21:00） |
| 作業内容 | グループ別セレクト（栽培管理 / 定植・播種 / 収穫・出荷調整 / 機械・設備 / 出荷・販売 / 事務・管理 / 準備・段取り / 休憩・移動 / その他） |
| 場所 | チェックボックスで絞り込み（水田 / クレソン畑 / 畑 / ハウス / その他） |
| 作物 | 圃場を選ぶと自動補完（田→米、クレソン圃場→クレソン）。ハウス・畑は手入力 |
| 作業者 | デフォルト「ひろあき」。複数の場合はカンマ区切りで記入 |
| メモ | 収穫量・農薬名・特記事項など自由記述 |

### 場所フィルターの使い方
場所セレクトの上にあるチェックボックスで表示グループを絞り込める。水田だけの日は水田以外のチェックを外すと選択肢がすっきりする。

### データの保存
ブラウザの `localStorage` に自動保存される。同じブラウザで開く限りデータは保持される。**ブラウザを変えるとデータが引き継がれないので、PCでは同じブラウザを使い続けること。**

### キーボードショートカット

| ショートカット | 動作 |
|---|---|
| `Ctrl/Cmd + ←` | 前日へ移動 |
| `Ctrl/Cmd + →` | 翌日へ移動 |
| `Ctrl/Cmd + Enter` | 追加（＋ 追加ボタンと同じ） |

### エクスポート
画面下部のエクスポートボタンから出力形式を選択できる。

| ボタン | 出力内容 |
|---|---|
| JSON（当日） | 表示中の日付のデータのみ |
| JSON（全期間） | localStorage 内の全データ |
| Neo4j Cypher | 全データをNeo4j投入用のCypherに変換 |
| ⬇ DL（全期間） | 全データをJSONファイルとしてダウンロード |

**推奨運用：週に一度「⬇ DL（全期間）」でJSONをダウンロードしてバックアップする。**

---

## nanaka_farm_lots.html — 栽培ロットビューア

### 起動方法
ファイルをダブルクリックしてブラウザで開く。サーバー不要。

### 画面構成

**統計バー（上部）**
- 総ロット数・進行中ロット数・登録面積合計・作物種類数を表示

**作付けタイムライン**
- 2026年1月〜12月の横軸ガントチャート
- 赤い縦線が今日の位置を示す
- 薄い色のバーが育苗・準備期間、濃い色が収穫期間

**ステータスフィルター**
- `すべて` / `栽培中` / `育苗中` / `播種済み` / `計画中` で絞り込み

**ロットカード**
- 各ロットの詳細情報（播種・定植・収穫予定日・面積・植え替えサイクル）
- 圃場ポリゴン名（Neo4j Fudeノードとの接続）
- 後作の連鎖表示（例：クレソン → かぼちゃ等）

### 2026年登録済みロット

| ロットID | 作物 | 場所 | 面積 | 状態 |
|---|---|---|---|---|
| LOT-2026-KURESON-KM-01 | クレソン | 熊本市 | — | 栽培中 |
| LOT-2026-KURESON-KJ-01 | クレソン | 久住 | 300a | 育苗中 |
| LOT-2026-KONEGI-KM-01 | 小ねぎ | 熊本市 10a畑 | 10a | 計画中 |
| LOT-2026-KABOCHA-KM-01 | かぼちゃ等 | 熊本市 クレソン跡 | 10a | 播種済み |
| LOT-2026-SUIZENJI-KJ-01 | 水前寺菜 | 久住 特殊水田 | 90a | 計画中 |
| LOT-2026-KUUSINSAI-KJ-01 | 空芯菜 | 久住 特殊水田 | 90a | 計画中 |
| LOT-2026-NEGINAE-KM-01 | ねぎ苗 | 熊本市 10a畑（後作） | 10a | 計画中 |

### データ更新
ロット情報はHTMLファイル内のJavaScriptに直接埋め込まれている。Neo4jのデータが変わった場合はClaudeに「ロットビューアを更新して」と依頼することで再生成できる。

---

## nanaka_farm_pipeline.py — データ連携スクリプト

### セットアップ（初回のみ）

```bash
pip install requests python-dotenv

# .env ファイルを作成
cp .env.example .env
# .env を編集して NOTION_TOKEN を記入

# Notion DB を作成
python nanaka_farm_pipeline.py --setup
# 出力された NOTION_DB_ID を .env に追記
```

### 使い方

```bash
# WebUIのJSONをNotionに取り込む
python nanaka_farm_pipeline.py --import sessions.json

# NotionのデータをNeo4j用Cypherに変換
python nanaka_farm_pipeline.py --export-neo4j farm_log.cypher

# CypherをNeo4jに直接実行（neo4j ライブラリが必要）
python nanaka_farm_pipeline.py --run-neo4j farm_log.cypher
```

### 必要な環境変数（.env）

```
NOTION_TOKEN=secret_xxxx
NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
NOTION_DB_ID=（--setup後に追記）
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password
```

---

## 推奨運用フロー

```
毎日
  └─ nanaka_farm_log.html で作業を記録

週1回
  ├─ 「⬇ DL（全期間）」で sessions.json をダウンロード（バックアップ）
  └─ python nanaka_farm_pipeline.py --import sessions.json（Notionに同期）

随時
  ├─ nanaka_farm_lots.html で作付け状況を確認
  └─ python nanaka_farm_pipeline.py --export-neo4j（Neo4j分析用）
```

---

## システム全体の構成

```
nanaka_farm_log.html     ← 入力（PC・ブラウザ）
       ↓ JSON エクスポート
nanaka_farm_pipeline.py  ← 変換・送信
       ↓                        ↓
  Notion DB              Neo4j 知識グラフ
  （閲覧・共有）          （分析・生産履歴）
       ↑
  nanaka_farm_lots.html  ← 栽培ロット確認（PC・ブラウザ）
```

---

## よくある質問

**Q. データが消えてしまった**
別のブラウザで開いていないか確認。ChromeのデータはChromeにしか残らない。「⬇ DL」でこまめにバックアップをとっておくと安心。

**Q. 過去の日付を入力したい**
日付ピッカーで過去の日付を選択すれば入力できる。5年分の手帳データも同様に遡って入力可能。

**Q. 作業内容や場所の選択肢を変えたい**
HTMLファイルをテキストエディタで開き、`<optgroup>` / `<option>` タグを編集する。またはClaudeに依頼する。

**Q. nanaka_farm_lots.html のロット情報を更新したい**
Neo4j Desktop でロット情報を更新した後、Claudeに「ロットビューアを最新データで再生成して」と依頼する。

---

*最終更新: 2026-03-24 / ナナカファーム × Claude*
