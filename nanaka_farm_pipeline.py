"""
ナナカファーム 農作業日報パイプライン
=====================================

【正しいデータフロー】
  Web UI（入力）
      ↓ ☁ Gistに保存（毎日・1クリック）
  GitHub Gist（クラウドバックアップ）
      ↓ --import-gist / --today
  Neo4j（Single Source of Truth・分析）
      ↓ --report-weekly / --visualize
  Notion（週報・共有）／ Google Driveフォルダ（日報・長期保存）

【コマンド一覧】

  ◎ 日次（作業後・任意）:
    python nanaka_farm_pipeline.py --today
      → 今日分Gistインポート + 日報HTML生成（REPORT_OUTPUT_DIRに保存）

  ◎ 週次（週末・必須）:
    python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27
      → GistからNeo4jへインポート
    python nanaka_farm_pipeline.py --report-weekly --from 2026-03-21 --to 2026-03-27
      → 週報生成 → Notion投稿
    python nanaka_farm_pipeline.py --visualize --from 2026-03-21 --to 2026-03-27
      → ガントチャート＋比率グラフHTML生成

  ◎ 単体実行:
    python nanaka_farm_pipeline.py --report-daily 2026-03-27
      → 指定日の日報HTML生成（REPORT_OUTPUT_DIRに保存）
    python nanaka_farm_pipeline.py --import-gist --from DATE --to DATE --dry-run
      → 書き込みなしで動作確認

  △ 旧フロー（非推奨・互換性のため残存）:
    python nanaka_farm_pipeline.py --import sessions.json
    python nanaka_farm_pipeline.py --setup
    python nanaka_farm_pipeline.py --export-neo4j output.cypher

必要なライブラリ:
  pip install requests python-dotenv neo4j plotly

環境変数 (.env):
  GIST_TOKEN=ghp_xxxx               # ← 必須
  GIST_ID=xxxx                      # ← 必須
  GIST_ID_HARVEST=xxxx              # 省略時はGIST_IDと同じ
  NEO4J_URI=bolt://localhost:7687   # ← 必須
  NEO4J_USER=neo4j                  # ← 必須
  NEO4J_PASSWORD=xxxx               # ← 必須
  REPORT_OUTPUT_DIR=C:\\path\\to\\Google Drive\\nanaka_farm_logs  # 日報保存先
  NOTION_TOKEN=secret_xxxx          # 週報Notion投稿用
  NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
"""

import os
import json
import argparse
from datetime import datetime
from pathlib import Path

try:
    import requests
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    print("必要なライブラリをインストールしてください: pip install requests python-dotenv")
    raise

# ─── 定数 ────────────────────────────────────────────────────────────────────

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"

TASK_COLORS = {
    # 栽培管理
    "見回り": "green", "観察": "green", "水管理": "blue",
    "除草": "yellow", "施肥": "orange", "農薬散布": "red",
    # 定植・収穫
    "田植え": "green", "定植": "green", "播種": "green",
    "収穫": "brown", "稲刈り": "brown",
    # 機械・設備
    "機械整備": "gray", "調整": "blue",
    # 出荷・販売
    "荷造り": "yellow", "出荷": "yellow", "直売": "purple", "配送": "blue",
    # 事務・管理
    "資料準備": "gray", "資材購入": "orange",
    "ミーティング": "pink", "会議・打ち合わせ": "pink", "事務作業": "gray",
    # 準備・段取り
    "見回り準備": "green", "水管理準備": "blue", "除草準備": "yellow",
    "施肥準備": "orange", "農薬散布準備": "red", "田植え準備": "green",
    "収穫準備": "brown", "播種準備": "green", "出荷準備": "yellow",
    "機械整備準備": "gray",
    # その他
    "その他": "default",
}

FIELD_COLORS = {
    "水田A": "blue", "水田B": "blue",
    "クレソン圃場A": "green", "クレソン圃場B": "green",
    "農機具小屋": "gray", "事務所": "gray",
    "直売所": "purple", "圃場外": "default",
}

CROP_MAP = {
    "水田A": "米", "水田B": "米",
    "クレソン圃場A": "クレソン", "クレソン圃場B": "クレソン",
}

# ─── Notion クライアント ──────────────────────────────────────────────────────

def notion_headers():
    token = os.getenv("NOTION_TOKEN")
    if not token:
        raise ValueError("NOTION_TOKEN が設定されていません (.env を確認)")
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_VERSION,
    }

def notion_get(path):
    r = requests.get(f"{NOTION_API}{path}", headers=notion_headers())
    r.raise_for_status()
    return r.json()

def notion_post(path, body):
    r = requests.post(f"{NOTION_API}{path}", headers=notion_headers(), json=body)
    r.raise_for_status()
    return r.json()

def notion_patch(path, body):
    r = requests.patch(f"{NOTION_API}{path}", headers=notion_headers(), json=body)
    r.raise_for_status()
    return r.json()


# ─── セットアップ：Notion DB 作成 ────────────────────────────────────────────

def setup_notion_db() -> str:
    """
    Notionに「作業セッション記録」データベースを作成し、DBのIDを返す。
    初回のみ実行。
    """
    parent_page_id = os.getenv("NOTION_PARENT_PAGE_ID",
                                "32b2dfb6-2835-816a-9d5f-c45126e61325")

    print(f"📋 Notion DBを作成中... (親ページ: {parent_page_id})")

    db = notion_post("/databases", {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "icon": {"type": "emoji", "emoji": "📝"},
        "title": [{"type": "text", "text": {"content": "作業セッション記録"}}],
        "properties": {
            "Name": {"title": {}},
            "日付": {"date": {}},
            "開始": {"rich_text": {}},
            "終了": {"rich_text": {}},
            "作業時間(分)": {"number": {"format": "number"}},
            "作業内容": {
                "select": {
                    "options": [
                        {"name": k, "color": v}
                        for k, v in TASK_COLORS.items()
                    ]
                }
            },
            "場所": {
                "select": {
                    "options": [
                        {"name": k, "color": v}
                        for k, v in FIELD_COLORS.items()
                    ]
                }
            },
            "作物": {
                "select": {
                    "options": [
                        {"name": "米", "color": "yellow"},
                        {"name": "クレソン", "color": "green"},
                        {"name": "共通", "color": "gray"},
                    ]
                }
            },
            "メモ": {"rich_text": {}},
            "Neo4j同期": {"checkbox": {}},
        },
    })

    db_id = db["id"]
    print(f"✅ DB作成完了: {db['url']}")
    print(f"\n.env に以下を追加してください:")
    print(f"  NOTION_DB_ID={db_id}\n")
    return db_id


# ─── インポート：JSON → Notion ────────────────────────────────────────────────

def t2m(t: str) -> int:
    """'08:30' → 510 (分)"""
    h, m = map(int, t.split(":"))
    return h * 60 + m

def guess_crop(field: str) -> str:
    return CROP_MAP.get(field, "共通")

def import_json_to_notion(json_path: str):
    """
    WebアプリがエクスポートしたJSONをNotionのDBに一括インポート。
    形式: {"2026-03-16": [{id, start, end, task, field, notes}, ...], ...}
    """
    db_id = os.getenv("NOTION_DB_ID")
    if not db_id:
        print("⚠️  NOTION_DB_ID が未設定です。先に --setup を実行してください。")
        return

    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    sessions_all = [
        (date, s)
        for date, sessions in data.items()
        for s in sessions
    ]

    print(f"📥 {len(sessions_all)} 件のセッションをインポート中...")

    for i, (date, s) in enumerate(sessions_all, 1):
        duration = t2m(s["end"]) - t2m(s["start"])
        title = f"{date} {s['start']}〜{s['end']} {s['task']}"
        if s.get("field"):
            title += f" @ {s['field']}"

        props = {
            "Name":        {"title": [{"text": {"content": title}}]},
            "日付":         {"date": {"start": date}},
            "開始":         {"rich_text": [{"text": {"content": s["start"]}}]},
            "終了":         {"rich_text": [{"text": {"content": s["end"]}}]},
            "作業時間(分)": {"number": duration},
            "作業内容":     {"select": {"name": s["task"]}},
            "Neo4j同期":    {"checkbox": False},
        }
        if s.get("field"):
            props["場所"]  = {"select": {"name": s["field"]}}
            props["作物"]  = {"select": {"name": guess_crop(s["field"])}}
        if s.get("notes"):
            props["メモ"] = {"rich_text": [{"text": {"content": s["notes"]}}]}

        notion_post("/pages", {
            "parent": {"database_id": db_id},
            "properties": props,
        })
        print(f"  [{i}/{len(sessions_all)}] {title}")

    print(f"\n✅ インポート完了: {len(sessions_all)} 件")


# ─── エクスポート：Notion → Neo4j Cypher ─────────────────────────────────────

def export_neo4j(output_path: str):
    """
    NotionDBの未同期レコードをNeo4j Cypherに変換して書き出す。
    はたらく日記（既存Neo4jシステム）のスキーマと互換。
    """
    db_id = os.getenv("NOTION_DB_ID")
    if not db_id:
        print("⚠️  NOTION_DB_ID が未設定です。")
        return

    print(f"📤 NotionからNeo4j Cypherを生成中...")

    # 未同期レコードのみ取得
    result = notion_post(f"/databases/{db_id}/query", {
        "filter": {
            "property": "Neo4j同期",
            "checkbox": {"equals": False}
        },
        "sorts": [{"property": "日付", "direction": "ascending"}],
    })

    pages = result.get("results", [])
    if not pages:
        print("  同期対象のレコードがありません。")
        return

    lines = [
        "// ナナカファーム 農作業日報 → Neo4j インポート",
        f"// 生成日時: {datetime.now().isoformat()}",
        f"// 件数: {len(pages)}",
        "",
        "// 制約の作成（初回のみ）",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Date) REQUIRE d.date IS UNIQUE;",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (t:TaskType) REQUIRE t.name IS UNIQUE;",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (f:Field) REQUIRE f.name IS UNIQUE;",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (c:Crop) REQUIRE c.name IS UNIQUE;",
        "",
    ]

    synced_ids = []

    for page in pages:
        p = page["properties"]
        pid = page["id"].replace("-", "")[:12]

        def txt(prop_name):
            arr = p.get(prop_name, {}).get("rich_text", [])
            return arr[0]["plain_text"] if arr else ""

        def sel(prop_name):
            s = p.get(prop_name, {}).get("select")
            return s["name"] if s else ""

        date  = (p.get("日付", {}).get("date") or {}).get("start", "")
        start = txt("開始")
        end   = txt("終了")
        dur   = p.get("作業時間(分)", {}).get("number", 0) or 0
        task  = sel("作業内容")
        field = sel("場所")
        crop  = sel("作物")
        memo  = txt("メモ").replace('"', "'")

        if not (date and start and task):
            continue

        lines.append(f"// {date} {start}〜{end} {task}" + (f" @ {field}" if field else ""))
        lines.append(f'MERGE (d_{pid}:Date {{date: "{date}"}})')
        lines.append(f'MERGE (t_{pid}:TaskType {{name: "{task}"}})')
        if field:
            lines.append(f'MERGE (f_{pid}:Field {{name: "{field}"}})')
        if crop:
            lines.append(f'MERGE (c_{pid}:Crop {{name: "{crop}"}})')

        ws_props = (
            f'id: "{pid}", date: "{date}", '
            f'startTime: "{start}", endTime: "{end}", durationMin: {dur}'
        )
        if memo:
            ws_props += f', notes: "{memo}"'

        lines.append(f"CREATE (ws_{pid}:WorkSession {{{ws_props}}})")
        lines.append(f"CREATE (ws_{pid})-[:ON_DATE]->(d_{pid})")
        lines.append(f"CREATE (ws_{pid})-[:TASK_TYPE]->(t_{pid})")
        if field:
            lines.append(f"CREATE (ws_{pid})-[:IN_FIELD]->(f_{pid})")
        if crop:
            lines.append(f"CREATE (ws_{pid})-[:FOR_CROP]->(c_{pid})")
        lines.append("")

        synced_ids.append(page["id"])

    Path(output_path).write_text("\n".join(lines), encoding="utf-8")
    print(f"✅ Cypher生成完了: {output_path} ({len(pages)} 件)")

    # Notionの同期フラグを更新
    print(f"🔄 Notionの Neo4j同期フラグを更新中...")
    for pid in synced_ids:
        notion_patch(f"/pages/{pid}", {
            "properties": {"Neo4j同期": {"checkbox": True}}
        })
    print(f"✅ 同期フラグ更新完了: {len(synced_ids)} 件\n")


# ─── Neo4j 直接インポート（オプション） ──────────────────────────────────────

def run_neo4j(cypher_path: str):
    """
    生成したCypherをNeo4jに直接実行。
    neo4j-driver が必要: pip install neo4j
    """
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("neo4j ドライバが未インストールです: pip install neo4j")
        return

    uri  = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    pwd  = os.getenv("NEO4J_PASSWORD", "")

    cypher = Path(cypher_path).read_text(encoding="utf-8")
    statements = [s.strip() for s in cypher.split(";") if s.strip() and not s.strip().startswith("//")]

    driver = GraphDatabase.driver(uri, auth=(user, pwd))
    with driver.session() as session:
        for stmt in statements:
            session.run(stmt)
    driver.close()
    print(f"✅ Neo4jへのインポート完了: {len(statements)} ステートメント実行")



# ─── --import-gist：GitHub Gist → Neo4j 直接インポート ───────────────────────
# 要求工学（FR-01〜09 / NFR-01〜05）に基づく実装
# 実装順序：FR-07（制約）→ FR-01（Gist取得）→ FR-02（フィルタ）
#           → FR-08/09（欠損検出）→ FR-03/04（WS登録）→ FR-05/06（HR登録）

GITHUB_API = "https://api.github.com"

def _gist_headers():
    """FR-01 / NFR-04: GitHub API認証ヘッダー（.envから取得）"""
    token = os.getenv("GIST_TOKEN")
    if not token:
        print("❌ GIST_TOKEN が設定されていません。.env を確認してください。")
        raise SystemExit(3)
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

def _neo4j_driver():
    """NFR-03: Neo4j接続（未起動時はわかりやすいメッセージで終了）"""
    try:
        from neo4j import GraphDatabase
        from neo4j.exceptions import ServiceUnavailable
    except ImportError:
        print("❌ neo4j ドライバが未インストールです: pip install neo4j")
        raise SystemExit(2)

    uri  = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER",     "neo4j")
    pwd  = os.getenv("NEO4J_PASSWORD", "")

    try:
        driver = GraphDatabase.driver(uri, auth=(user, pwd))
        driver.verify_connectivity()
        return driver
    except Exception:
        print("❌ Neo4jに接続できません。Neo4j Desktop でDBを起動してから再実行してください。")
        print(f"   接続先: {uri}")
        raise SystemExit(2)

def _ensure_constraints(session):
    """
    FR-07 / AF-02: UNIQUE制約を最初に設定する（冪等・IF NOT EXISTS）
    Alloy検証で「この制約はfact（公理）として必須」と確認済み。
    他のすべての処理より先に実行する。
    """
    constraints = [
        "CREATE CONSTRAINT IF NOT EXISTS FOR (ws:WorkSession)    REQUIRE ws.id IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (hr:HarvestRecord)  REQUIRE hr.id IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Date)            REQUIRE d.date IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (t:TaskType)        REQUIRE t.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (f:Field)           REQUIRE f.name IS UNIQUE",
        "CREATE CONSTRAINT IF NOT EXISTS FOR (w:Worker)          REQUIRE w.name IS UNIQUE",
    ]
    for c in constraints:
        session.run(c)
    print("  ✅ UNIQUE制約を確認・設定しました（FR-07）")

def _fetch_gist_json(gist_id, filename):
    """
    FR-01: GitHub GistからJSONを取得する
    AF-01: Gistに重複idがあっても許容（エラーにしない）
    """
    r = requests.get(
        f"{GITHUB_API}/gists/{gist_id}",
        headers=_gist_headers(),
        timeout=15,
    )
    if r.status_code == 401:
        print("❌ GitHub認証に失敗しました。GIST_TOKENを確認してください。")
        raise SystemExit(1)
    if r.status_code != 200:
        print(f"❌ Gist取得失敗: HTTP {r.status_code}")
        raise SystemExit(1)

    gist = r.json()
    if filename not in gist.get("files", {}):
        print(f"⚠️  Gistに {filename} が見つかりません。スキップします。")
        return None

    content = gist["files"][filename].get("content", "")
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        print(f"❌ JSONパースエラー ({filename}): {e}")
        raise SystemExit(1)

def _filter_sessions(data, from_date, to_date):
    """
    FR-02: 指定期間のセッションをフィルタする
    入力はGistのJSON形式 {"YYYY-MM-DD": [...sessions...]}
    """
    filtered = {}
    for date_str, sessions in data.items():
        if from_date <= date_str <= to_date:
            filtered[date_str] = sessions
    return filtered

def _check_missing_dates(filtered, from_date, to_date):
    """
    FR-08 / FR-09: 期間内の欠損日を検出して警告
    欠損 = Gistに保存し忘れた可能性がある日
    処理は継続する（警告のみ）
    """
    import logging
    from datetime import date, timedelta

    start = datetime.strptime(from_date, "%Y-%m-%d").date()
    end   = datetime.strptime(to_date,   "%Y-%m-%d").date()
    all_dates = set()
    d = start
    while d <= end:
        all_dates.add(d.strftime("%Y-%m-%d"))
        d += timedelta(days=1)

    session_dates = set(filtered.keys())
    missing = sorted(all_dates - session_dates)

    if missing:
        print(f"\n  ⚠️  欠損日が {len(missing)} 件あります（FR-08）:")
        for m in missing:
            logging.warning(f"[{m}] セッションが0件です。Gist保存忘れの可能性があります。")
            print(f"     WARNING: [{m}] セッションが0件 — Gist保存忘れの可能性")
        print()
    else:
        print(f"  ✅ 欠損日なし（全{len(all_dates)}日分のデータを確認）")
    return missing

def _import_work_sessions(session, filtered, dry_run=False):
    """
    FR-03 / FR-04: WorkSessionノードをMERGEしリレーションを張る
    NFR-01: MERGE文で冪等性を保証（何度実行しても重複しない）
    AF-01: Gistに重複idがあっても最後の値で上書き（エラーにしない）
    """
    total = 0
    duplicates = 0
    seen_ids = set()

    for date_str, sessions in sorted(filtered.items()):
        for s in sessions:
            sid = s.get("id")
            if not sid:
                continue

            # AF-01: Gist重複idの検出（警告して続行）
            if sid in seen_ids:
                duplicates += 1
                print(f"  ⚠️  Gist内に重複id: {sid}（上書きします）")
            seen_ids.add(sid)

            dur = 0
            try:
                from datetime import datetime as dt
                s_time = dt.strptime(s.get("start","00:00"), "%H:%M")
                e_time = dt.strptime(s.get("end",  "00:00"), "%H:%M")
                dur = int((e_time - s_time).seconds / 60)
            except Exception:
                pass

            worker = s.get("worker") or "不明"

            if not dry_run:
                # FR-03: WorkSession MERGE（id一意キー）
                session.run("""
                    MERGE (ws:WorkSession {id: $id})
                    SET ws.date        = $date,
                        ws.startTime   = $start,
                        ws.endTime     = $end,
                        ws.durationMin = $dur,
                        ws.task        = $task,
                        ws.field       = $field,
                        ws.crop        = $crop,
                        ws.worker      = $worker,
                        ws.notes       = $notes
                """, {
                    "id":     sid,
                    "date":   date_str,
                    "start":  s.get("start",""),
                    "end":    s.get("end",""),
                    "dur":    dur,
                    "task":   s.get("task",""),
                    "field":  s.get("field",""),
                    "crop":   s.get("crop",""),
                    "worker": worker,
                    "notes":  s.get("notes",""),
                })

                # FR-04: Date / TaskType / Field / Worker ノードとリレーション
                session.run("""
                    MERGE (d:Date     {date: $date})
                    MERGE (t:TaskType {name: $task})
                    MERGE (f:Field    {name: $field})
                    MERGE (w:Worker   {name: $worker})
                    WITH d, t, f, w
                    MATCH (ws:WorkSession {id: $id})
                    MERGE (ws)-[:ON_DATE]   ->(d)
                    MERGE (ws)-[:TASK_TYPE] ->(t)
                    MERGE (ws)-[:IN_FIELD]  ->(f)
                    MERGE (ws)-[:BY_WORKER] ->(w)
                """, {
                    "id":     sid,
                    "date":   date_str,
                    "task":   s.get("task",""),
                    "field":  s.get("field",""),
                    "worker": worker,
                })
            total += 1

    return total, duplicates

def _import_harvest_records(session, records, dry_run=False):
    """
    FR-05 / FR-06: HarvestRecordノードをMERGEし、WorkSessionにJOINキーで照合
    JOINキー = date + harvest_time + primary_worker（AF-03: 健全と確認済み）
    """
    total = 0
    joined = 0
    unmatched = 0

    for r in records:
        rid = r.get("id")
        if not rid:
            continue

        if not dry_run:
            # FR-05: HarvestRecord MERGE
            session.run("""
                MERGE (hr:HarvestRecord {id: $id})
                SET hr.date            = $date,
                    hr.field           = $field,
                    hr.lot_id          = $lot_id,
                    hr.harvest_time    = $harvest_time,
                    hr.primary_worker  = $primary_worker,
                    hr.sub_workers     = $sub_workers,
                    hr.cases           = $cases,
                    hr.harvest_kg      = $harvest_kg,
                    hr.product_kg      = $product_kg,
                    hr.discard_cases   = $discard_cases,
                    hr.notes           = $notes
            """, {
                "id":             rid,
                "date":           r.get("date",""),
                "field":          r.get("field",""),
                "lot_id":         r.get("lot_id",""),
                "harvest_time":   r.get("harvest_time",""),
                "primary_worker": r.get("primary_worker",""),
                "sub_workers":    r.get("sub_workers",""),
                "cases":          r.get("cases", 0),
                "harvest_kg":     r.get("harvest_kg"),
                "product_kg":     r.get("product_kg"),
                "discard_cases":  r.get("discard_cases"),
                "notes":          r.get("notes",""),
            })

            # FR-06: WorkSessionとのJOIN照合（date + harvest_time + primary_worker）
            match_result = session.run("""
                MATCH (hr:HarvestRecord {id: $id})
                MATCH (ws:WorkSession)
                WHERE ws.date      = hr.date
                  AND ws.startTime = hr.harvest_time
                  AND ws.worker CONTAINS hr.primary_worker
                  AND ws.task IN ['収穫', '稲刈り']
                MERGE (ws)-[:MEASURED_AS]->(hr)
                RETURN count(ws) AS matched
            """, {"id": rid})

            matched = match_result.single()["matched"]
            if matched > 0:
                joined += 1
            else:
                unmatched += 1
                import logging
                logging.warning(
                    f"[HarvestRecord {rid}] WorkSessionが見つかりません "
                    f"(date={r.get('date')}, time={r.get('harvest_time')}, "
                    f"worker={r.get('primary_worker')})"
                )
        total += 1

    return total, joined, unmatched


def import_from_gist(from_date, to_date, dry_run=False):
    """
    メイン処理：GitHub Gist → Neo4j 直接インポート
    コマンド: python nanaka_farm_pipeline.py --import-gist --from DATE --to DATE

    実装順序（要求工学 FR-07優先を遵守）:
      Step 0: UNIQUE制約確認・設定（FR-07 / AF-02）
      Step 1: Gistからデータ取得（FR-01）
      Step 2: 期間フィルタ（FR-02）
      Step 3: 欠損日検出・警告（FR-08/09）
      Step 4: WorkSession登録（FR-03/04）
      Step 5: HarvestRecord登録（FR-05/06）
    """
    gist_id         = os.getenv("GIST_ID")
    gist_id_harvest = os.getenv("GIST_ID_HARVEST", gist_id)  # 同じGistでも可

    if not gist_id:
        print("❌ GIST_ID が設定されていません。.env を確認してください。")
        raise SystemExit(3)

    mode = "【DRY RUN】" if dry_run else ""
    print(f"\n🌿 ナナカファーム --import-gist {mode}")
    print(f"   期間: {from_date} 〜 {to_date}")
    print(f"   Gist: {gist_id}\n")

    # ── Step 0: Neo4j接続 & UNIQUE制約（FR-07 / AF-02）─────────────────────
    print("【Step 0】 Neo4j接続・UNIQUE制約確認")
    if not dry_run:
        driver = _neo4j_driver()
        with driver.session() as neo4j_session:
            _ensure_constraints(neo4j_session)
    else:
        print("  (dry-run: Neo4j接続をスキップ)")

    # ── Step 1: Gistからデータ取得（FR-01）──────────────────────────────────
    print("\n【Step 1】 Gistからデータ取得")
    sessions_raw = _fetch_gist_json(gist_id, "nanaka_farm_sessions.json")
    if sessions_raw is None:
        sessions_raw = {}
    print(f"  ✅ WorkSession元データ: {sum(len(v) for v in sessions_raw.values())} 件")

    harvests_raw = _fetch_gist_json(gist_id_harvest, "nanaka_harvest_records.json")
    if harvests_raw is None:
        harvests_raw = []
    # HarvestRecordはリスト形式
    if isinstance(harvests_raw, dict):
        harvests_list = [item for v in harvests_raw.values() for item in (v if isinstance(v, list) else [v])]
    else:
        harvests_list = harvests_raw
    print(f"  ✅ HarvestRecord元データ: {len(harvests_list)} 件")

    # ── Step 2: 期間フィルタ（FR-02）────────────────────────────────────────
    print(f"\n【Step 2】 期間フィルタ（{from_date} 〜 {to_date}）")
    filtered_sessions  = _filter_sessions(sessions_raw, from_date, to_date)
    filtered_harvests  = [h for h in harvests_list
                          if from_date <= h.get("date","") <= to_date]
    ws_count = sum(len(v) for v in filtered_sessions.values())
    print(f"  WorkSession: {ws_count} 件 / HarvestRecord: {len(filtered_harvests)} 件")

    # ── Step 3: 欠損日検出（FR-08/09）───────────────────────────────────────
    print("\n【Step 3】 欠損日チェック")
    missing = _check_missing_dates(filtered_sessions, from_date, to_date)

    if dry_run:
        print("\n【Dry Run 完了】Neo4jへの書き込みは行いません。")
        print(f"  登録予定: WorkSession {ws_count} 件 / HarvestRecord {len(filtered_harvests)} 件")
        return

    # ── Step 4 & 5: Neo4jへの登録──────────────────────────────────────────
    with driver.session() as neo4j_session:
        # Step 4: WorkSession登録（FR-03/04）
        print("\n【Step 4】 WorkSession → Neo4j")
        ws_total, ws_dup = _import_work_sessions(neo4j_session, filtered_sessions)
        dup_msg = f"（うち重複id: {ws_dup} 件上書き）" if ws_dup else ""
        print(f"  ✅ WorkSession登録完了: {ws_total} 件 {dup_msg}")

        # Step 5: HarvestRecord登録（FR-05/06）
        print("\n【Step 5】 HarvestRecord → Neo4j")
        hr_total, hr_joined, hr_unmatched = _import_harvest_records(
            neo4j_session, filtered_harvests
        )
        print(f"  ✅ HarvestRecord登録完了: {hr_total} 件")
        print(f"     JOIN成功: {hr_joined} 件 / JOIN未照合: {hr_unmatched} 件")
        if hr_unmatched:
            print("     ⚠️  未照合レコードは harvest_time または primary_worker を確認してください")

    driver.close()

    print(f"\n{'='*50}")
    print(f"✅ --import-gist 完了")
    print(f"   WorkSession  : {ws_total} 件登録")
    print(f"   HarvestRecord: {hr_total} 件登録（JOIN {hr_joined} 件）")
    if missing:
        print(f"   ⚠️  欠損日      : {len(missing)} 件（Gist保存忘れを確認）")
    print(f"{'='*50}\n")


# ─── --visualize：Neo4j → Plotly HTML 可視化 ─────────────────────────────────
# Neo4jからWorkSessionを直接取得してガントチャート＋比率グラフを生成する

def visualize_sessions(from_date, to_date):
    """
    メイン処理：Neo4j → Plotly HTML
    コマンド: python nanaka_farm_pipeline.py --visualize --from DATE --to DATE
    出力: nanaka_viz_FROMDATE_TODATE.html（pipeline.pyと同じフォルダ）
    """
    try:
        import plotly.graph_objects as go
        from plotly.io import to_html
    except ImportError:
        print("❌ plotlyが未インストールです: pip install plotly")
        raise SystemExit(1)

    print(f"\n📊 ナナカファーム --visualize")
    print(f"   期間: {from_date} 〜 {to_date}\n")

    # ── Neo4j接続・データ取得 ─────────────────────────────────────────────────
    driver = _neo4j_driver()
    with driver.session() as neo4j_session:

        # WorkSession全件取得
        result = neo4j_session.run("""
            MATCH (ws:WorkSession)
            WHERE ws.date >= $from_date AND ws.date <= $to_date
            RETURN ws.id AS id, ws.date AS date, ws.startTime AS start,
                   ws.endTime AS end, ws.task AS task,
                   ws.field AS field, ws.worker AS worker,
                   ws.durationMin AS dur, ws.notes AS notes
            ORDER BY ws.date, ws.startTime
        """, {"from_date": from_date, "to_date": to_date})
        sessions = [dict(r) for r in result]

    driver.close()

    if not sessions:
        print(f"⚠️  期間内にデータがありません: {from_date} 〜 {to_date}")
        raise SystemExit(0)

    print(f"  ✅ WorkSession取得: {len(sessions)} 件")

    # ── カテゴリ分類 ──────────────────────────────────────────────────────────
    POST_TASKS  = {'調整','調整準備','洗浄','袋詰め','荷造り','収穫準備','出荷準備'}
    HARV_TASKS  = {'収穫','稲刈り'}
    SHIP_TASKS  = {'配送','出荷','直売'}
    FARM_TASKS  = {'見回り','施肥','農薬散布','播種','定植','草刈り','水管理','除草剤散布'}
    BREAK_TASKS = {'休憩','昼食','移動'}

    CAT_COLORS = {
        'post':    '#D85A30',
        'harvest': '#854F0B',
        'ship':    '#3B6EA8',
        'farm':    '#3B8A5A',
        'admin':   '#8A8A86',
        'break':   '#C8C4BC',
    }
    CAT_NAMES = {
        'post':    '後工程（調整・洗浄・袋詰め）',
        'harvest': '収穫',
        'ship':    '出荷・配送',
        'farm':    '農作業（施肥・農薬・播種など）',
        'admin':   '事務・管理',
        'break':   '休憩・昼食・移動',
    }

    def get_cat(task):
        if task in POST_TASKS:  return 'post'
        if task in HARV_TASKS:  return 'harvest'
        if task in SHIP_TASKS:  return 'ship'
        if task in FARM_TASKS:  return 'farm'
        if task in BREAK_TASKS: return 'break'
        return 'admin'

    def t2h(ts):
        if not ts: return 0
        try:
            h, m = map(int, ts.split(':'))
            return h + m / 60
        except Exception:
            return 0

    # ── Y軸ラベル（日付×作業者）の構築 ──────────────────────────────────────
    DOW = {'月':'月','火':'火','水':'水','木':'木','金':'金','土':'土','日':'日'}
    from datetime import datetime as dt
    DOW_JP = ['月','火','水','木','金','土','日']

    # ユニークな（日付, 作業者）を順序保持で収集
    seen = set()
    rows = []
    for s in sessions:
        date   = s['date']
        worker_raw = s.get('worker') or 'ひろあき'
        # 「ひろあき、ゆかり」のような複合は主作業者のみ
        worker = worker_raw.split('、')[0].split(',')[0].strip()
        key = (date, worker)
        if key not in seen:
            seen.add(key)
            rows.append(key)

    # Y軸ラベルテキストを生成
    def make_label(date, worker):
        try:
            d = dt.strptime(date, '%Y-%m-%d')
            dow = DOW_JP[d.weekday()]
            dstr = f"{d.month}/{d.day}（{dow}）"
        except Exception:
            dstr = date
        if worker == 'ゆかり':
            return f'<span style="color:#4A9A6A">{worker}</span>'
        return f'<b>{dstr}</b><br><span style="font-size:10px;color:#888">{worker}</span>'

    y_labels = [make_label(d, w) for d, w in rows]
    row_index = {key: i for i, key in enumerate(rows)}

    # ── グラフ1：ガントチャート ───────────────────────────────────────────────
    fig_gantt = go.Figure()
    added_cats = set()

    for s in sessions:
        date   = s['date']
        worker_raw = s.get('worker') or 'ひろあき'
        worker = worker_raw.split('、')[0].split(',')[0].strip()
        key    = (date, worker)
        if key not in row_index:
            continue

        cat   = get_cat(s.get('task',''))
        color = CAT_COLORS[cat]
        x0    = t2h(s.get('start',''))
        x1    = t2h(s.get('end',''))
        if x1 <= x0: x1 += 24

        y_idx = row_index[key]
        show_legend = cat not in added_cats
        added_cats.add(cat)

        fig_gantt.add_trace(go.Bar(
            name=CAT_NAMES[cat],
            x=[x1 - x0],
            base=[x0],
            y=[y_labels[y_idx]],
            orientation='h',
            marker_color=color,
            marker_line_width=1.5 if cat == 'post' else 0,
            marker_line_color='rgba(0,0,0,0.25)',
            legendgroup=cat,
            showlegend=show_legend,
            hovertemplate=(
                f"<b>{s.get('task','')}</b><br>"
                f"{s.get('start','')}〜{s.get('end','')}<br>"
                f"{s.get('field','')}"
                + (f"<br>{s.get('notes','')[:40]}..." if s.get('notes') and len(s.get('notes','')) > 40 else (f"<br>{s.get('notes','')}" if s.get('notes') else ''))
                + "<extra></extra>"
            ),
            opacity=0.92,
        ))

    tickvals = list(range(5, 22))
    ticktext = [f'{h}:00' for h in tickvals]

    fig_gantt.update_layout(
        title=dict(
            text=f'作業タイムライン（{from_date} 〜 {to_date}）',
            font=dict(size=15, color='#333')
        ),
        barmode='overlay',
        height=max(320, len(rows) * 38 + 120),
        margin=dict(l=160, r=20, t=50, b=40),
        xaxis=dict(
            range=[5, 21.5],
            tickvals=tickvals,
            ticktext=ticktext,
            tickfont=dict(size=10, color='#888'),
            gridcolor='rgba(0,0,0,0.07)',
            showgrid=True,
        ),
        yaxis=dict(
            categoryorder='array',
            categoryarray=y_labels[::-1],
            tickfont=dict(size=11),
        ),
        plot_bgcolor='#fafaf8',
        paper_bgcolor='#ffffff',
        legend=dict(
            orientation='h', yanchor='bottom', y=1.02,
            xanchor='left', x=0, font=dict(size=11),
        ),
        font=dict(family='-apple-system, Hiragino Sans, Yu Gothic UI, sans-serif'),
    )

    # ── 後工程比率の集計 ─────────────────────────────────────────────────────
    from collections import defaultdict
    daily_harvest = defaultdict(float)
    daily_post    = defaultdict(float)
    daily_yukari  = defaultdict(float)
    daily_pair    = defaultdict(bool)

    for s in sessions:
        date = s['date']
        dur  = (s.get('dur') or 0) / 60.0
        task = s.get('task','')
        worker = s.get('worker','')

        if task in HARV_TASKS:
            daily_harvest[date] += dur
        if task in POST_TASKS:
            daily_post[date] += dur
            if 'ゆかり' in worker:
                daily_yukari[date] += dur
        if 'ゆかり' in worker:
            daily_pair[date] = True

    all_dates = sorted(set(s['date'] for s in sessions))

    ratios  = []
    yukaris = []
    hiros   = []
    pairs   = []
    xlabels = []

    for date in all_dates:
        h = daily_harvest[date]
        p = daily_post[date]
        y = daily_yukari[date]
        ratio = round(p / h, 1) if h > 0 else 0
        ratios.append(ratio)
        yukaris.append(round(y, 1))
        hiros.append(round(p - y, 1))
        pairs.append(daily_pair[date])
        try:
            d = dt.strptime(date, '%Y-%m-%d')
            dow = DOW_JP[d.weekday()]
            xlabels.append(f"{d.month}/{d.day}<br>（{dow}）")
        except Exception:
            xlabels.append(date)

    # ── グラフ2：後工程比率 棒グラフ ─────────────────────────────────────────
    fig_ratio = go.Figure()

    solo_x  = [xlabels[i] for i, p in enumerate(pairs) if not p]
    solo_y  = [ratios[i]  for i, p in enumerate(pairs) if not p]
    pair_x  = [xlabels[i] for i, p in enumerate(pairs) if p]
    pair_y  = [ratios[i]  for i, p in enumerate(pairs) if p]

    if solo_x:
        fig_ratio.add_trace(go.Bar(
            name='単独作業日', x=solo_x, y=solo_y,
            marker_color='#E8904A',
            text=[f'{v}倍' for v in solo_y],
            textposition='outside',
            textfont=dict(size=12, color='#E8904A'),
            hovertemplate='<b>%{x}</b><br>後工程比率：%{y}倍<extra></extra>',
        ))
    if pair_x:
        fig_ratio.add_trace(go.Bar(
            name='二人体制日', x=pair_x, y=pair_y,
            marker_color='#4A9A6A',
            text=[f'{v}倍' for v in pair_y],
            textposition='outside',
            textfont=dict(size=12, color='#4A9A6A'),
            hovertemplate='<b>%{x}</b><br>後工程比率：%{y}倍（二人）<extra></extra>',
        ))

    max_ratio = max(ratios) if ratios else 8
    fig_ratio.add_hline(
        y=max_ratio,
        line_dash='dash', line_color='#e24b4a', line_width=1.5,
        annotation_text=f'期間最大（{max_ratio}倍）',
        annotation_position='right',
        annotation_font=dict(color='#e24b4a', size=10),
    )

    fig_ratio.update_layout(
        title=dict(
            text='後工程比率（後工程時間 ÷ 収穫時間）',
            font=dict(size=15, color='#333')
        ),
        height=320,
        margin=dict(l=60, r=140, t=50, b=40),
        yaxis=dict(
            title='比率（倍）',
            range=[0, max(ratios + [8]) * 1.2],
            tickfont=dict(size=11),
            gridcolor='rgba(0,0,0,0.07)',
        ),
        xaxis=dict(tickfont=dict(size=11)),
        plot_bgcolor='#fafaf8',
        paper_bgcolor='#ffffff',
        barmode='group',
        legend=dict(font=dict(size=11)),
        font=dict(family='-apple-system, Hiragino Sans, Yu Gothic UI, sans-serif'),
    )

    # ── グラフ3：作業者別後工程（積み上げ棒） ─────────────────────────────────
    fig_workers = go.Figure()
    fig_workers.add_trace(go.Bar(
        name='ひろあき', x=xlabels, y=hiros,
        marker_color='#E8904A',
        hovertemplate='ひろあき：%{y}h<extra></extra>',
    ))
    fig_workers.add_trace(go.Bar(
        name='ゆかり', x=xlabels, y=yukaris,
        marker_color='#4A9A6A',
        hovertemplate='ゆかり：%{y}h<extra></extra>',
    ))
    fig_workers.update_layout(
        title=dict(text='後工程の作業者別負担', font=dict(size=15, color='#333')),
        barmode='stack', height=300,
        margin=dict(l=60, r=20, t=50, b=40),
        yaxis=dict(title='後工程時間（h）', gridcolor='rgba(0,0,0,0.07)'),
        xaxis=dict(tickfont=dict(size=11)),
        plot_bgcolor='#fafaf8', paper_bgcolor='#ffffff',
        legend=dict(font=dict(size=11)),
        font=dict(family='-apple-system, Hiragino Sans, Yu Gothic UI, sans-serif'),
    )

    # ── HTML組み立て・出力 ────────────────────────────────────────────────────
    total_ws  = len(sessions)
    total_post_h = round(sum(daily_post.values()), 1)
    total_harv_h = round(sum(daily_harvest.values()), 1)
    yukari_total = round(sum(daily_yukari.values()), 1)

    html_parts = [
        '<!DOCTYPE html><html lang="ja"><head><meta charset="UTF-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1.0">',
        f'<title>ナナカファーム 作業分析 {from_date}〜{to_date}</title>',
        '<style>',
        'body{font-family:-apple-system,"Hiragino Sans","Yu Gothic UI",sans-serif;',
        'background:#f5f4f0;margin:0;padding:20px;-webkit-print-color-adjust:exact;print-color-adjust:exact;}',
        'h1{font-size:15px;color:#333;font-weight:500;margin-bottom:2px;}',
        '.subtitle{font-size:11px;color:#888;margin-bottom:16px;}',
        '.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px;}',
        '.stat{background:#fff;border-radius:8px;padding:11px 14px;border:0.5px solid rgba(0,0,0,0.1);}',
        '.stat-n{font-size:20px;font-weight:500;color:#1a1a18;}',
        '.stat-l{font-size:10px;color:#9a9a96;margin-top:3px;}',
        '.card{background:#fff;border-radius:8px;border:0.5px solid rgba(0,0,0,0.1);',
        'padding:4px;margin-bottom:14px;}',
        '.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;}',
        '</style></head><body>',
        f'<h1>🌿 ナナカファーム 作業分析レポート</h1>',
        f'<div class="subtitle">{from_date} 〜 {to_date} &nbsp;|&nbsp; '
        f'Neo4j WorkSession {total_ws}件 &nbsp;|&nbsp; 生成: {dt.now().strftime("%Y-%m-%d %H:%M")}</div>',
        '<div class="stats">',
        f'<div class="stat"><div class="stat-n">{total_ws}</div><div class="stat-l">セッション数</div></div>',
        f'<div class="stat"><div class="stat-n" style="color:#D85A30">{total_post_h}<span style="font-size:13px">h</span></div>'
        f'<div class="stat-l">後工程合計</div></div>',
        f'<div class="stat"><div class="stat-n">{total_harv_h}<span style="font-size:13px">h</span></div>'
        f'<div class="stat-l">収穫合計</div></div>',
        f'<div class="stat"><div class="stat-n" style="color:#4A9A6A">{yukari_total}<span style="font-size:13px">h</span></div>'
        f'<div class="stat-l">ゆかり稼働</div></div>',
        '</div>',
        '<div class="card">',
        to_html(fig_gantt, full_html=False, include_plotlyjs='cdn', config={'responsive': True}),
        '</div>',
        '<div class="grid2">',
        '<div class="card">',
        to_html(fig_ratio, full_html=False, include_plotlyjs=False, config={'responsive': True}),
        '</div>',
        '<div class="card">',
        to_html(fig_workers, full_html=False, include_plotlyjs=False, config={'responsive': True}),
        '</div>',
        '</div>',
        '</body></html>',
    ]

    output_path = Path(__file__).parent / f"nanaka_viz_{from_date}_{to_date}.html"
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(html_parts))

    print(f"\n{'='*50}")
    print(f"✅ --visualize 完了")
    print(f"   ファイル: {output_path.name}")
    print(f"   セッション数: {total_ws} 件")
    print(f"   後工程: {total_post_h}h / 収穫: {total_harv_h}h")
    if yukari_total > 0:
        print(f"   ゆかり稼働: {yukari_total}h")
    print(f"{'='*50}\n")
    print(f"💡 ブラウザで開いてください: {output_path}")




# ─── レポート共通設定 ──────────────────────────────────────────────────────────

REPORT_OUTPUT_DIR_ENV = "REPORT_OUTPUT_DIR"

# デフォルト出力先：Google Driveデスクトップ同期フォルダ想定
# .envの REPORT_OUTPUT_DIR で変更可能
# 例: REPORT_OUTPUT_DIR=C:\Users\hiroaki\Google Drive\nanaka_farm_logs
def _report_dir() -> Path:
    d = os.getenv(REPORT_OUTPUT_DIR_ENV)
    if d:
        p = Path(d)
    else:
        p = Path(__file__).parent / "nanaka_farm_logs"
    p.mkdir(parents=True, exist_ok=True)
    return p

DOW_JP = ['月','火','水','木','金','土','日']

def _fmt_date(date_str: str) -> str:
    """'2026-03-27' → '2026年3月27日（金）'"""
    try:
        d = datetime.strptime(date_str, '%Y-%m-%d')
        return f"{d.year}年{d.month}月{d.day}日（{DOW_JP[d.weekday()]}）"
    except Exception:
        return date_str

def _fmt_hm(minutes: int) -> str:
    """分 → '10.0h' または '10h30m'"""
    h = minutes // 60
    m = minutes % 60
    if m == 0:
        return f"{h}h"
    return f"{h}h{m}m"


# ─── 圃場管理チェック：農薬散布・施肥 経過日数 ─────────────────────────────────────

def _check_field_maintenance():
    """
    クレソン圃場の農薬散布・施肥経過日数をチェックする。
    返り値: [{'field': 'クレソン圃場A', 'task': '農薬散布', 'last_date': '2026-03-27',
              'days': 6, 'status': '✅ 正常（6日経過）', 'level': 'ok'}, ...]
    """
    driver = _neo4j_driver()
    with driver.session() as s:
        result = s.run("""
            MATCH (ws:WorkSession)
            WHERE ws.task IN ['農薬散布', '施肥']
              AND ws.field CONTAINS 'クレソン'
            WITH ws.field AS 圃場,
                 ws.task AS 作業種別,
                 max(ws.date) AS 最終実施日
            WITH 圃場, 作業種別, 最終実施日,
                 duration.inDays(date(最終実施日), date()).days AS 経過日数
            RETURN 圃場 AS field, 作業種別 AS task, 最終実施日 AS last_date, 経過日数 AS days,
                   CASE
                     WHEN 経過日数 >= 14 THEN 'alert'
                     WHEN 経過日数 >= 7  THEN 'warning'
                     ELSE 'ok'
                   END AS level
            ORDER BY 経過日数 DESC
        """)
        records = []
        for r in result:
            days = r['days']
            if days >= 14:
                status = f'⚠ 要対応（{days}日経過）'
            elif days >= 7:
                status = f'△ 注意（{days}日経過）'
            else:
                status = f'✅ 正常（{days}日経過）'
            records.append({
                'field': r['field'],
                'task': r['task'],
                'last_date': r['last_date'],
                'days': days,
                'status': status,
                'level': r['level'],
            })
    driver.close()
    return records


# ─── --report-daily：日報生成 → Google Driveフォルダに保存 ────────────────────

def report_daily(date: str):
    """
    指定日のWorkSessionからHTML日報を生成してREPORT_OUTPUT_DIRに保存する。
    用途：インシデント振り返り・長期保存。
    """
    driver = _neo4j_driver()
    with driver.session() as s:
        result = s.run("""
            MATCH (ws:WorkSession)
            WHERE ws.date = $date
            RETURN ws.startTime AS start, ws.endTime AS end,
                   ws.task AS task, ws.field AS field,
                   ws.worker AS worker, ws.durationMin AS dur,
                   ws.notes AS notes
            ORDER BY ws.startTime
        """, {"date": date})
        sessions = [dict(r) for r in result]
    driver.close()

    if not sessions:
        print(f"⚠️  {date} のデータがありません。先に --import-gist を実行してください。")
        raise SystemExit(0)

    POST_TASKS  = {'調整','調整準備','洗浄','袋詰め','収穫準備','出荷準備'}
    HARV_TASKS  = {'収穫','稲刈り'}
    FARM_TASKS  = {'農薬散布','施肥','播種','定植','草刈り','水管理','見回り','除草剤散布'}
    BREAK_TASKS = {'休憩','昼食','移動','その他'}

    total_min   = sum(s['dur'] or 0 for s in sessions)
    break_min   = sum(s['dur'] or 0 for s in sessions if s['task'] in BREAK_TASKS)
    post_min    = sum(s['dur'] or 0 for s in sessions if s['task'] in POST_TASKS)
    harvest_min = sum(s['dur'] or 0 for s in sessions if s['task'] in HARV_TASKS)
    farm_min    = sum(s['dur'] or 0 for s in sessions if s['task'] in FARM_TASKS)
    work_min    = total_min - break_min
    ratio       = round(post_min / harvest_min, 1) if harvest_min > 0 else None

    workers     = sorted(set(s['worker'] or '' for s in sessions if s['worker']))
    fields      = sorted(set(s['field']  or '' for s in sessions if s['field']))
    tasks_uniq  = list(dict.fromkeys(s['task'] for s in sessions if s['task']))

    # 特記事項抽出（農薬・施肥・インシデント的メモを持つセッション）
    incidents = [s for s in sessions
                 if s['task'] in {'農薬散布','施肥'} or
                 (s['notes'] and any(kw in s['notes']
                  for kw in ['虫','病','枯','倒','ロス','故障','異常','注意','確認']))]

    date_label = _fmt_date(date)

    # 圃場管理チェック
    field_records = _check_field_maintenance()
    field_check_html = ''
    if field_records:
        # 14日以上のレコードがある場合は背景を黄色で強調
        has_alert = any(r['level'] == 'alert' for r in field_records)
        bg_style = 'background:#fff3cd;' if has_alert else 'background:#f8f8f6;'
        items = ''.join(
            f'<li style="margin:4px 0">{r["field"]} - <b>{r["task"]}</b>: 最終{r["last_date"]}（{r["days"]}日経过） {r["status"]}</li>'
            for r in field_records
        )
        field_check_html = f'<div style="{bg_style}border:1px solid rgba(0,0,0,0.1);border-radius:6px;padding:10px 14px;margin:14px 0"><b>🌾 圃場管理チェック</b><ul style="margin:6px 0 0 16px;font-size:12px">{items}</ul></div>'

    # ── HTMLレンダリング ──────────────────────────────────────────────────────
    def tag(t, content, style=''):
        st = f' style="{style}"' if style else ''
        return f'<{t}{st}>{content}</{t}>'

    rows_html = ''
    for s in sessions:
        task  = s.get('task','')
        is_post = task in POST_TASKS
        is_harv = task in HARV_TASKS
        is_farm = task in FARM_TASKS
        color = ('#D85A30' if is_post else
                 '#854F0B' if is_harv else
                 '#3B8A5A' if is_farm else
                 '#8A8A86')
        bg    = f'{color}18'
        border= f'border-left:3px solid {color};'
        notes = s.get('notes') or ''
        rows_html += f"""
        <tr style="background:{bg};{border}">
          <td style="white-space:nowrap;padding:4px 8px;color:#555">{s.get('start','')}〜{s.get('end','')}</td>
          <td style="padding:4px 8px;font-weight:500;color:{color}">{task}</td>
          <td style="padding:4px 8px;color:#555">{s.get('field','')}</td>
          <td style="padding:4px 8px;color:#333;font-size:12px">{notes}</td>
        </tr>"""

    incident_html = ''
    if incidents:
        items = ''.join(
            f'<li style="margin:4px 0"><b>{s["task"]}</b> {s.get("notes","")}</li>'
            for s in incidents
        )
        incident_html = f'<div style="background:#fff3cd;border:1px solid #ffc107;border-radius:6px;padding:10px 14px;margin:14px 0"><b>⚠ 特記事項</b><ul style="margin:6px 0 0 16px">{items}</ul></div>'

    ratio_html = ''
    if ratio is not None:
        color = '#4A9A6A' if ratio <= 3 else ('#E8904A' if ratio <= 5 else '#D85A30')
        ratio_html = f'<span style="color:{color};font-weight:600">{ratio}倍</span>'
    else:
        ratio_html = '<span style="color:#aaa">—（収穫なし）</span>'

    html = f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="UTF-8">
<title>日報 {date}</title>
<style>
body{{font-family:-apple-system,"Hiragino Sans","Yu Gothic UI",sans-serif;
     background:#f5f4f0;margin:0;padding:20px;font-size:13px;
     -webkit-print-color-adjust:exact;print-color-adjust:exact}}
.card{{background:#fff;border-radius:8px;border:0.5px solid rgba(0,0,0,.1);
       padding:16px 20px;margin-bottom:14px}}
h1{{font-size:16px;font-weight:500;color:#333;margin:0 0 4px}}
.sub{{font-size:11px;color:#888;margin-bottom:16px}}
.stats{{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-bottom:14px}}
.stat{{background:#f8f8f6;border-radius:6px;padding:8px 12px;border:0.5px solid rgba(0,0,0,.08)}}
.stat-n{{font-size:17px;font-weight:500;color:#1a1a18}}
.stat-l{{font-size:9px;color:#9a9a96;margin-top:2px}}
table{{width:100%;border-collapse:collapse}}
th{{font-size:10px;color:#aaa;text-align:left;padding:4px 8px;border-bottom:1px solid #eee}}
</style></head><body>
<h1>📋 日報 {date_label}</h1>
<div class="sub">作業者: {' / '.join(workers)} ｜ 圃場: {' / '.join(f for f in fields if f not in ('事務所','農機具小屋','圃場外'))} ｜ 生成: {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

<div class="stats">
  <div class="stat"><div class="stat-n">{_fmt_hm(total_min)}</div><div class="stat-l">拘束時間</div></div>
  <div class="stat"><div class="stat-n">{_fmt_hm(work_min)}</div><div class="stat-l">実働時間</div></div>
  <div class="stat"><div class="stat-n" style="color:#D85A30">{_fmt_hm(post_min)}</div><div class="stat-l">後工程</div></div>
  <div class="stat"><div class="stat-n" style="color:#854F0B">{_fmt_hm(harvest_min)}</div><div class="stat-l">収穫</div></div>
  <div class="stat"><div class="stat-n">{ratio_html}</div><div class="stat-l">後工程比率</div></div>
</div>

{field_check_html}
{incident_html}

<div class="card">
  <table>
    <tr><th>時刻</th><th>作業</th><th>場所</th><th>メモ</th></tr>
    {rows_html}
  </table>
</div>
</body></html>"""

    out_path = _report_dir() / f"nanaka_daily_{date}.html"
    out_path.write_text(html, encoding='utf-8')

    print(f"  ✅ 日報を保存: {out_path}")
    if ratio is not None:
        print(f"     後工程比率: {ratio}倍（後工程{_fmt_hm(post_min)} / 収穫{_fmt_hm(harvest_min)}）")
    if incidents:
        print(f"     ⚠ 特記事項: {len(incidents)}件（{', '.join(s['task'] for s in incidents)}）")


# ─── --report-weekly：週報生成 → Notion ──────────────────────────────────────

def report_weekly(from_date: str, to_date: str):
    """
    指定週のWorkSessionを集計して週報テキストをNotionに投稿する。
    """
    driver = _neo4j_driver()
    with driver.session() as s:
        result = s.run("""
            MATCH (ws:WorkSession)
            WHERE ws.date >= $from_date AND ws.date <= $to_date
            WITH ws.date AS date,
                 count(ws) AS cnt,
                 sum(ws.durationMin) AS totalMin,
                 sum(CASE WHEN ws.task IN ['休憩','昼食','移動','その他']
                     THEN ws.durationMin ELSE 0 END) AS breakMin,
                 sum(CASE WHEN ws.task IN ['調整','調整準備','洗浄','袋詰め','収穫準備','出荷準備']
                     THEN ws.durationMin ELSE 0 END) AS postMin,
                 sum(CASE WHEN ws.task IN ['収穫','稲刈り']
                     THEN ws.durationMin ELSE 0 END) AS harvestMin,
                 collect(DISTINCT ws.task) AS tasks,
                 collect(DISTINCT CASE WHEN ws.worker CONTAINS 'ゆかり' OR ws.worker = 'ゆかり'
                     THEN 'ゆかり' ELSE null END) AS yukari_flag
            ORDER BY date
            RETURN date, cnt, totalMin, breakMin, postMin, harvestMin, tasks, yukari_flag
        """, {"from_date": from_date, "to_date": to_date})
        rows = [dict(r) for r in result]
    driver.close()

    if not rows:
        print(f"⚠️  {from_date}〜{to_date} のデータがありません。")
        raise SystemExit(0)

    # 集計
    total_sessions = sum(r['cnt'] for r in rows)
    total_min      = sum(r['totalMin'] for r in rows)
    break_min      = sum(r['breakMin'] for r in rows)
    post_min       = sum(r['postMin'] for r in rows)
    harvest_min    = sum(r['harvestMin'] for r in rows)
    work_min       = total_min - break_min
    avg_ratio      = round(post_min / harvest_min, 1) if harvest_min > 0 else None
    yukari_days    = sum(1 for r in rows if 'ゆかり' in (r['yukari_flag'] or []))

    # 日別インデックス
    daily_lines = []
    for r in rows:
        d     = r['date']
        label = _fmt_date(d)
        ratio = round(r['postMin'] / r['harvestMin'], 1) if r['harvestMin'] > 0 else None
        yukari= 'ゆかり' in (r['yukari_flag'] or [])
        pair  = '（二人）' if yukari else ''
        ratio_str = f'後工程比率{ratio}倍' if ratio else '収穫なし'
        tasks_str = '・'.join(list(dict.fromkeys(r['tasks']))[:4])
        daily_lines.append(
            f"  {label}: {tasks_str}{pair} ／ {ratio_str}"
        )

    # 週報本文
    from_label = _fmt_date(from_date)
    to_label   = _fmt_date(to_date)
    body = (
        f"【週報】{from_label}〜{to_label}\n\n"
        f"今週はクレソンの収穫・調整作業を中心に実施しました。\n"
        f"{'ゆかりが' + str(yukari_days) + '日間参加しました。' if yukari_days else 'ひろあき単独での作業が中心でした。'}\n\n"
        f"■ 週間サマリー\n"
        f"・総セッション数: {total_sessions}件\n"
        f"・拘束時間: {_fmt_hm(total_min)} ／ 実働: {_fmt_hm(work_min)}\n"
        f"・後工程合計: {_fmt_hm(post_min)}（実働の{round(post_min/work_min*100) if work_min else 0}%）\n"
        f"・収穫合計: {_fmt_hm(harvest_min)}\n"
        f"・後工程比率（平均）: {avg_ratio}倍\n"
        + (f"・ゆかり稼働: {yukari_days}日間\n" if yukari_days else '')
        + f"\n■ 日別作業実績\n"
        + '\n'.join(daily_lines)
    )

    # Notion投稿
    notion_token = os.getenv("NOTION_TOKEN")
    parent_page  = os.getenv("NOTION_PARENT_PAGE_ID",
                              "32b2dfb6-2835-816a-9d5f-c45126e61325")
    if not notion_token:
        print("⚠️  NOTION_TOKEN が未設定です。週報テキストをターミナルに出力します。\n")
        print(body)
        return

    # Notionページ作成
    page_title = f"週報 {from_date}〜{to_date}"
    page = requests.post(
        f"{NOTION_API}/pages",
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        },
        json={
            "parent": {"type": "page_id", "page_id": parent_page},
            "icon":   {"type": "emoji", "emoji": "📅"},
            "properties": {"title": [{"type": "text", "text": {"content": page_title}}]},
        }
    )
    page.raise_for_status()
    page_id = page.json()["id"]

    # ブロック追加
    blocks = [{"type": "paragraph",
               "paragraph": {"rich_text": [{"type": "text", "text": {"content": line}}]}}
              for line in body.split('\n')]
    requests.patch(
        f"{NOTION_API}/blocks/{page_id}/children",
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        },
        json={"children": blocks[:100]}  # Notion API上限
    )
    print(f"  ✅ 週報をNotionに投稿: {page_title}")
    print(f"     URL: https://notion.so/{page_id.replace('-','')}")


# ─── --report-monthly：月報生成 → Notion ───────────────────────────────────────

def _get_month_range(year: int, month: int) -> tuple[str, str]:
    """年月から月初・月末の日付文字列を返す"""
    import calendar
    from datetime import date

    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    return first_day.strftime('%Y-%m-%d'), last_day.strftime('%Y-%m-%d')

def report_monthly(year: int, month: int):
    """
    指定月のWorkSessionを集計して月報テキストをNotionに投稿する。
    コマンド: python nanaka_farm_pipeline.py --report-monthly YEAR MONTH
    """
    import sys
    # WindowsコンソールでUnicodeを出力するための設定
    if sys.platform == 'win32':
        sys.stdout.reconfigure(encoding='utf-8')

    from_date, to_date = _get_month_range(year, month)

    driver = _neo4j_driver()
    with driver.session() as s:
        # 日別集計
        result = s.run("""
            MATCH (ws:WorkSession)
            WHERE ws.date >= $from_date AND ws.date <= $to_date
            WITH ws.date AS date,
                 count(ws) AS cnt,
                 sum(ws.durationMin) AS totalMin,
                 sum(CASE WHEN ws.task IN ['休憩','昼食','移動','その他']
                     THEN ws.durationMin ELSE 0 END) AS breakMin,
                 sum(CASE WHEN ws.task IN ['調整','調整準備','洗浄','袋詰め','収穫準備','出荷準備']
                     THEN ws.durationMin ELSE 0 END) AS postMin,
                 sum(CASE WHEN ws.task IN ['収穫','稲刈り']
                     THEN ws.durationMin ELSE 0 END) AS harvestMin,
                 collect(DISTINCT ws.task) AS tasks,
                 collect(DISTINCT CASE WHEN ws.worker CONTAINS 'ゆかり' OR ws.worker = 'ゆかり'
                     THEN 'ゆかり' ELSE null END) AS yukari_flag
            ORDER BY date
            RETURN date, cnt, totalMin, breakMin, postMin, harvestMin, tasks, yukari_flag
        """, {"from_date": from_date, "to_date": to_date})
        rows = [dict(r) for r in result]
    driver.close()

    if not rows:
        print(f"⚠️  {year}年{month}月 のデータがありません。")
        raise SystemExit(0)

    # 月間集計
    total_sessions = sum(r['cnt'] for r in rows)
    total_min      = sum(r['totalMin'] for r in rows)
    break_min      = sum(r['breakMin'] for r in rows)
    post_min       = sum(r['postMin'] for r in rows)
    harvest_min    = sum(r['harvestMin'] for r in rows)
    work_min       = total_min - break_min
    avg_ratio      = round(post_min / harvest_min, 1) if harvest_min > 0 else None
    yukari_days    = sum(1 for r in rows if 'ゆかり' in (r['yukari_flag'] or []))

    # 週別集計（月報特有）
    import datetime
    weekly_data = []
    for r in rows:
        d = datetime.datetime.strptime(r['date'], '%Y-%m-%d').date()
        # ISO週番号でグルーピング
        iso_week = d.isocalendar()
        week_key = (iso_week[0], iso_week[1])  # (年, 週番号)

        if not weekly_data or weekly_data[-1][0] != week_key:
            weekly_data.append([week_key, 0, 0, 0, 0, 0, []])  # (key, セッション数, 総時間, 休憩, 後工程, 収穫, 日付リスト)

        w = weekly_data[-1]
        w[1] += r['cnt']
        w[2] += r['totalMin']
        w[3] += r['breakMin']
        w[4] += r['postMin']
        w[5] += r['harvestMin']
        w[6].append(r['date'])

    # 週別サマリー文字列生成
    weekly_lines = []
    for w in weekly_data:
        dates = w[6]
        if not dates:
            continue
        w_cnt, w_total, w_break, w_post, w_harv = w[1:6]
        w_work = w_total - w_break
        w_ratio = round(w_post / w_harv, 1) if w_harv > 0 else None
        start_label = _fmt_date(dates[0])
        end_label = _fmt_date(dates[-1])
        ratio_str = f'後工程比率{w_ratio}倍' if w_ratio else '収穫なし'
        weekly_lines.append(
            f"  {start_label}〜{end_label}: 実働{_fmt_hm(w_work)} ／ {ratio_str}"
        )

    # 日別インデックス（最大15日まで表示・それ以降は集約）
    daily_lines = []
    for i, r in enumerate(rows):
        d     = r['date']
        label = _fmt_date(d)
        ratio = round(r['postMin'] / r['harvestMin'], 1) if r['harvestMin'] > 0 else None
        yukari= 'ゆかり' in (r['yukari_flag'] or [])
        pair  = '👥' if yukari else ''
        ratio_str = f'後{ratio}倍' if ratio else '-'
        tasks_str = '・'.join(list(dict.fromkeys(r['tasks']))[:3])

        if i < 15:
            daily_lines.append(
                f"  {label}{pair}: {tasks_str} ／ {ratio_str}"
            )
        elif i == 15 and len(rows) > 16:
            daily_lines.append(f"  ... （中略：{len(rows) - 16}日分）")
        elif i >= len(rows) - 1 and len(rows) > 16:
            daily_lines.append(
                f"  {label}{pair}: {tasks_str} ／ {ratio_str}"
            )

    # 月報本文
    month_label = f"{year}年{month}月"
    body = (
        f"【月報】{month_label}\n\n"
        f"今月はクレソンの収穫・調整作業を中心に実施しました。\n"
        f"{'ゆかりが' + str(yukari_days) + '日間参加しました。' if yukari_days else 'ひろあき単独での作業が中心でした。'}\n\n"
        f"■ 月間サマリー\n"
        f"・総セッション数: {total_sessions}件\n"
        f"・拘束時間: {_fmt_hm(total_min)} ／ 実働: {_fmt_hm(work_min)}\n"
        f"・後工程合計: {_fmt_hm(post_min)}（実働の{round(post_min/work_min*100) if work_min else 0}%）\n"
        f"・収穫合計: {_fmt_hm(harvest_min)}\n"
        f"・後工程比率（月平均）: {avg_ratio}倍\n"
        + (f"・ゆかり稼働: {yukari_days}日間\n" if yukari_days else '')
        + f"\n■ 週別サマリー\n"
        + '\n'.join(weekly_lines)
        + f"\n\n■ 日別作業実績（抜粋）\n"
        + '\n'.join(daily_lines)
    )

    # Notion投稿
    notion_token = os.getenv("NOTION_TOKEN")
    parent_page  = os.getenv("NOTION_PARENT_PAGE_ID",
                              "32b2dfb6-2835-816a-9d5f-c45126e61325")
    if not notion_token:
        print("⚠️  NOTION_TOKEN が未設定です。月報テキストをターミナルに出力します。\n")
        print(body)
        return

    # Notionページ作成
    page_title = f"月報 {month_label}"
    page = requests.post(
        f"{NOTION_API}/pages",
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        },
        json={
            "parent": {"type": "page_id", "page_id": parent_page},
            "icon":   {"type": "emoji", "emoji": "📊"},
            "properties": {"title": [{"type": "text", "text": {"content": page_title}}]},
        }
    )
    page.raise_for_status()
    page_id = page.json()["id"]

    # ブロック追加
    blocks = [{"type": "paragraph",
               "paragraph": {"rich_text": [{"type": "text", "text": {"content": line}}]}}
              for line in body.split('\n')]
    requests.patch(
        f"{NOTION_API}/blocks/{page_id}/children",
        headers={
            "Authorization": f"Bearer {notion_token}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        },
        json={"children": blocks[:100]}  # Notion API上限
    )
    print(f"  ✅ 月報をNotionに投稿: {page_title}")
    print(f"     URL: https://notion.so/{page_id.replace('-','')}")


# ─── --today：今日分インポート + 日報生成（日次ショートカット） ────────────────

def run_today():
    """
    今日の日付でインポート→日報生成を一括実行するショートカット。
    作業記録入力後に実行してすぐ成果を確認するためのコマンド。
    """
    today = datetime.now().strftime('%Y-%m-%d')
    date_label = _fmt_date(today)
    print(f"\n🌿 ナナカファーム --today ({date_label})\n")

    # Step1: 今日分をGistからインポート
    print("【Step 1/3】 Gist → Neo4j インポート")
    import_from_gist(today, today)

    # Step2: 日報生成
    print("\n【Step 2/3】 日報生成")
    report_daily(today)

    # Step3: 圃場管理チェック
    print("\n【Step 3/3】 圃場管理チェック")
    records = _check_field_maintenance()
    if records:
        print("  農薬散布・施肥の経過日数:")
        for r in records:
            field = r['field']
            task = r['task']
            last_date = r['last_date']
            days = r['days']
            status = r['status']

            # 色付け（14日以上は赤字で強調）
            color_code = ''
            reset_code = ''
            if days >= 14:
                color_code = '\033[91m'  # 赤
                reset_code = '\033[0m'
            elif days >= 7:
                color_code = '\033[93m'  # 黄
                reset_code = '\033[0m'

            print(f"    {field}  {task}  最終: {last_date}  {days}日経過  {color_code}{status}{reset_code}")
    else:
        print("  データがありません。")

    print(f"\n{'='*50}")
    print(f"✅ --today 完了（{date_label}）")
    print(f"   日報フォルダ: {_report_dir()}")
    print(f"{'='*50}\n")


def main():
    parser = argparse.ArgumentParser(
        description="ナナカファーム 農作業日報パイプライン",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
コマンド例:
  # 今日分インポート + 日報生成（日次ショートカット）
  python nanaka_farm_pipeline.py --today

  # 週次インポート
  python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27

  # 日報生成（指定日）
  python nanaka_farm_pipeline.py --report-daily 2026-03-27

  # 週報生成 → Notion
  python nanaka_farm_pipeline.py --report-weekly --from 2026-03-21 --to 2026-03-27

  # 月報生成 → Notion
  python nanaka_farm_pipeline.py --report-monthly 2026 3

  # 可視化HTML生成
  python nanaka_farm_pipeline.py --visualize --from 2026-03-21 --to 2026-03-27
        """
    )

    # ── 日次ショートカット ──
    parser.add_argument("--today",        action="store_true",
                        help="今日分インポート + 日報生成（日次・任意）")

    # ── インポート ──
    parser.add_argument("--import-gist",  action="store_true",
                        help="GitHub Gist → Neo4j 直接インポート（週次）")
    parser.add_argument("--from",         dest="from_date",   metavar="YYYY-MM-DD",
                        help="開始日")
    parser.add_argument("--to",           dest="to_date",     metavar="YYYY-MM-DD",
                        help="終了日")
    parser.add_argument("--dry-run",      action="store_true",
                        help="書き込みなしで動作確認（--import-gist と共に使用）")

    # ── レポート ──
    parser.add_argument("--report-daily", dest="report_daily", metavar="YYYY-MM-DD",
                        help="日報生成 → REPORT_OUTPUT_DIR に保存")
    parser.add_argument("--report-weekly",action="store_true",
                        help="週報生成 → Notion（--from と --to が必要）")
    parser.add_argument("--report-monthly",dest="report_monthly", nargs=2,
                        metavar=("YEAR","MONTH"),
                        help="月報生成 → Notion")

    # ── 可視化 ──
    parser.add_argument("--visualize",    action="store_true",
                        help="Neo4j → Plotly HTML 可視化（--from と --to が必要）")

    # ── 旧フロー（互換性のため残存） ──
    parser.add_argument("--setup",        action="store_true",
                        help="[旧] Notion DBセットアップ")
    parser.add_argument("--import",       dest="import_json", metavar="FILE",
                        help="[旧] JSON → Notion インポート")
    parser.add_argument("--export-neo4j", dest="export_neo4j", metavar="FILE",
                        help="[旧] Notion → Neo4j Cypher エクスポート")
    parser.add_argument("--run-neo4j",    dest="run_neo4j",   metavar="FILE",
                        help="[旧] CypherファイルをNeo4jに直接実行")

    args = parser.parse_args()

    if args.today:
        run_today()
    elif args.import_gist:
        if not args.from_date or not args.to_date:
            parser.error("--import-gist には --from と --to が必要です")
        import_from_gist(args.from_date, args.to_date, dry_run=args.dry_run)
    elif args.report_daily:
        report_daily(args.report_daily)
    elif args.report_weekly:
        if not args.from_date or not args.to_date:
            parser.error("--report-weekly には --from と --to が必要です")
        report_weekly(args.from_date, args.to_date)
    elif args.report_monthly:
        try:
            year = int(args.report_monthly[0])
            month = int(args.report_monthly[1])
            if not (1 <= month <= 12):
                raise ValueError
        except ValueError:
            parser.error("--report-monthly には 年（数値）と 月（1-12）を指定してください")
        report_monthly(year, month)
    elif args.visualize:
        if not args.from_date or not args.to_date:
            parser.error("--visualize には --from と --to が必要です")
        visualize_sessions(args.from_date, args.to_date)
    elif args.setup:
        setup_notion_db()
    elif args.import_json:
        import_json_to_notion(args.import_json)
    elif args.export_neo4j:
        export_neo4j(args.export_neo4j)
    elif args.run_neo4j:
        run_neo4j(args.run_neo4j)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
