from flask import Flask, render_template, request, jsonify
import os
import requests
from datetime import datetime, timezone, timedelta
import json

app = Flask(__name__)

JST = timezone(timedelta(hours=9))

CROP_MAP = {
    "お手水1":                  "クレソン",
    "お手水4":                  "クレソン",
    "成道寺谷":                 "クレソン",
    "成道寺谷7":                "クレソン",
    "クレソン圃場A（成道寺谷）": "クレソン",
    "クレソン圃場B（お手水）":   "クレソン",
    "久住上段":                 "クレソン",
    "久住下段":                 "クレソン",
    "はたのはら（ハウス）":      "育苗",
    "事務所/その他":            "共通",
}

GITHUB_API = "https://api.github.com"


def _get_gist_headers():
    token = os.getenv("GIST_TOKEN")
    if not token:
        raise ValueError("GIST_TOKENが設定されていません")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _fetch_current_gist():
    gist_id = os.getenv("GIST_ID")
    if not gist_id:
        raise ValueError("GIST_IDが設定されていません")
    r = requests.get(
        f"{GITHUB_API}/gists/{gist_id}",
        headers=_get_gist_headers(),
        timeout=15,
    )
    if r.status_code != 200:
        raise Exception(f"Gist取得失敗: HTTP {r.status_code}")
    return r.json()


def _parse_sessions(gist):
    sessions_file = gist.get("files", {}).get("nanaka_farm_sessions.json", {})
    current_content = sessions_file.get("content", "{}")
    try:
        return json.loads(current_content)
    except json.JSONDecodeError:
        return {}


def _update_gist(gist_data, updated_content):
    gist_id = os.getenv("GIST_ID")
    r = requests.patch(
        f"{GITHUB_API}/gists/{gist_id}",
        headers=_get_gist_headers(),
        json={
            "files": {
                "nanaka_farm_sessions.json": {
                    "content": json.dumps(updated_content, ensure_ascii=False, indent=2)
                }
            }
        },
        timeout=15,
    )
    if r.status_code != 200:
        raise Exception(f"Gist更新失敗: HTTP {r.status_code}")
    return r.json()


@app.route("/")
def index():
    now = datetime.now(JST)
    return render_template("index.html", today=now)


@app.route("/history")
def history():
    """直近の記録一覧ページ"""
    now = datetime.now(JST)
    try:
        gist = _fetch_current_gist()
        sessions = _parse_sessions(gist)

        # 日付を新しい順にソートして直近7日分を取得
        sorted_dates = sorted(sessions.keys(), reverse=True)[:7]
        recent = []
        for date in sorted_dates:
            entries = sessions[date]
            # 各エントリにdurationを付与（start/endから計算）
            enriched = []
            for e in reversed(entries):  # 新しい順
                entry = dict(e)
                # durationMin を start/end から計算（なければ空）
                try:
                    s = datetime.strptime(entry.get("start", ""), "%H:%M")
                    en = datetime.strptime(entry.get("end", ""), "%H:%M")
                    diff = int((en - s).total_seconds() / 60)
                    if diff < 0:
                        diff += 24 * 60
                    entry["duration_label"] = _fmt_duration(diff)
                except Exception:
                    entry["duration_label"] = ""
                enriched.append(entry)
            recent.append({"date": date, "entries": enriched})

        return render_template("history.html", today=now, recent=recent)
    except Exception as e:
        return render_template("history.html", today=now, recent=[], error=str(e))


@app.route("/log", methods=["POST"])
def log():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"status": "error", "message": "リクエストボディが空です"}), 400

        task        = data.get("task")
        duration_min = data.get("durationMin")
        field       = data.get("field")
        worker      = data.get("worker", "ひろあき")
        notes       = data.get("notes", "")
        record_date = data.get("date")

        if not task or duration_min is None or not field:
            return jsonify({"status": "error", "message": "必須フィールドが不足しています"}), 400

        gist = _fetch_current_gist()
        sessions = _parse_sessions(gist)

        target_date = record_date or datetime.now(JST).strftime("%Y-%m-%d")
        now = datetime.now(JST)
        end_time   = now.strftime("%H:%M")
        start_dt   = now - timedelta(minutes=int(duration_min))
        start_time = start_dt.strftime("%H:%M")

        session_id = f"{now.strftime('%Y%m%d-%H%M%S')}-{task}"
        crop = CROP_MAP.get(field, "共通")

        new_session = {
            "id":     session_id,
            "start":  start_time,
            "end":    end_time,
            "task":   task,
            "field":  field,
            "crop":   crop,
            "worker": worker,
            "notes":  notes,
        }

        if target_date not in sessions:
            sessions[target_date] = []
        sessions[target_date].append(new_session)

        _update_gist(gist, sessions)
        return jsonify({"status": "ok", "message": "登録しました"})

    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


def _fmt_duration(minutes):
    if minutes <= 0:
        return ""
    h = minutes // 60
    m = minutes % 60
    if h == 0:
        return f"{m}分"
    if m == 0:
        return f"{h}時間"
    return f"{h}時間{m}分"


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
