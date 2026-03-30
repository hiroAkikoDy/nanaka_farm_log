"""
ナナカファーム 農作業日報パイプライン
=====================================
Web UI (JSON) → Notion DB → Neo4j Cypher
GitHub Gist  → Neo4j（直接インポート）

使い方:
  1. Notionデータベース初期セットアップ（初回のみ）:
       python nanaka_farm_pipeline.py --setup

  2. WebアプリからエクスポートしたJSONをNotionに取り込む:
       python nanaka_farm_pipeline.py --import sessions.json

  3. NotionのデータをNeo4j用Cypherにエクスポート:
       python nanaka_farm_pipeline.py --export-neo4j output.cypher

  4. GitHub GistからNeo4jへ直接インポート（週次自動化）:
       python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27
       python nanaka_farm_pipeline.py --import-gist --from 2026-03-21 --to 2026-03-27 --dry-run

必要なライブラリ:
  pip install requests python-dotenv neo4j

環境変数 (.env):
  NOTION_TOKEN=secret_xxxx           # Notion Integration Token
  NOTION_PARENT_PAGE_ID=32b2dfb6-2835-816a-9d5f-c45126e61325
  GIST_TOKEN=ghp_xxxx               # GitHub Personal Access Token (gistスコープ)
  GIST_ID=xxxx                      # nanaka_farm_sessions.json を含むGist ID
  GIST_ID_HARVEST=xxxx              # nanaka_harvest_records.json を含むGist ID（省略可）
  NEO4J_URI=bolt://localhost:7687
  NEO4J_USER=neo4j
  NEO4J_PASSWORD=xxxx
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


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="ナナカファーム 農作業日報パイプライン"
    )
    parser.add_argument("--setup",        action="store_true",
                        help="Notion DBを初期セットアップ（初回のみ）")
    parser.add_argument("--import",       dest="import_json", metavar="FILE",
                        help="JSON → Notion インポート")
    parser.add_argument("--export-neo4j", dest="export_neo4j", metavar="FILE",
                        help="Notion → Neo4j Cypher エクスポート")
    parser.add_argument("--run-neo4j",    dest="run_neo4j",   metavar="FILE",
                        help="CypherファイルをNeo4jに直接実行")

    # ── 新規追加：GitHub Gist → Neo4j 直接インポート ──
    parser.add_argument("--import-gist",  action="store_true",
                        help="GitHub Gist → Neo4j 直接インポート（週次自動化）")
    parser.add_argument("--from",         dest="from_date",   metavar="YYYY-MM-DD",
                        help="取得開始日（--import-gist と共に使用）")
    parser.add_argument("--to",           dest="to_date",     metavar="YYYY-MM-DD",
                        help="取得終了日（--import-gist と共に使用）")
    parser.add_argument("--dry-run",      action="store_true",
                        help="Neo4jへの書き込みを行わず確認のみ（--import-gist と共に使用）")

    args = parser.parse_args()

    if args.setup:
        setup_notion_db()
    elif args.import_json:
        import_json_to_notion(args.import_json)
    elif args.export_neo4j:
        export_neo4j(args.export_neo4j)
    elif args.run_neo4j:
        run_neo4j(args.run_neo4j)
    elif args.import_gist:
        if not args.from_date or not args.to_date:
            parser.error("--import-gist には --from と --to が必要です")
        import_from_gist(args.from_date, args.to_date, dry_run=args.dry_run)
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
