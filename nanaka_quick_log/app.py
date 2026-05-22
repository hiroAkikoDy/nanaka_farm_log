from flask import Flask, render_template, request, jsonify
import os
import requests
from datetime import datetime, timezone, timedelta
import json

app = Flask(__name__)

# JSTタイムゾーン設定
JST = timezone(timedelta(hours=9))

# 作物マップ
CROP_MAP = {
    "クレソン圃場A": "クレソン",
    "クレソン圃場A（成道寺谷）": "クレソン",
    "クレソン圃場B": "クレソン",
    "クレソン圃場B（お手水）": "クレソン",
    "お手水1": "クレソン",
    "お手水4": "クレソン",
    "久住上段": "クレソン",
    "久住下段": "クレソン",
    "事務所/その他": "共通",
}

# GitHub APIエンドポイント
GITHUB_API = "https://api.github.com"


def _get_gist_headers():
    """GitHub API認証ヘッダー"""
    token = os.getenv("GIST_TOKEN")
    if not token:
        raise ValueError("GIST_TOKENが設定されていません")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _fetch_current_gist():
    """現在のGist内容を取得"""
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


def _update_gist(gist_data, updated_content):
    """Gistを更新"""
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
    """トップページ - index.htmlを返す"""
    now = datetime.now(JST)
    return render_template("index.html", today=now)


@app.route("/log", methods=["POST"])
def log():
    """作業記録を受け取り、Gistに追記"""
    try:
        # リクエストボディを取得
        data = request.get_json()
        if not data:
            return jsonify({"status": "error", "message": "リクエストボディが空です"}), 400
        
        # 必須フィールドチェック
        task = data.get("task")
        duration_min = data.get("durationMin")
        field = data.get("field")
        worker = data.get("worker", "ひろあき")
        notes = data.get("notes", "")
        record_date = data.get("date")  # 記録日（YYYY-MM-DD形式）
        
        if not task or duration_min is None or not field:
            return jsonify({"status": "error", "message": "必須フィールドが不足しています"}), 400
        
        # 現在のGist内容を取得
        gist = _fetch_current_gist()
        
        # nanaka_farm_sessions.json をパース
        sessions_file = gist.get("files", {}).get("nanaka_farm_sessions.json", {})
        current_content = sessions_file.get("content", "{}")
        
        try:
            sessions = json.loads(current_content)
        except json.JSONDecodeError:
            sessions = {}
        
        # 記録日を決定（指定がなければ今日）
        if record_date:
            target_date = record_date
        else:
            target_date = datetime.now(JST).strftime("%Y-%m-%d")
        
        # 現在時刻（JST）を取得
        now = datetime.now(JST)
        
        # end時刻を生成（現在時刻をHH:MM形式に）
        end_time = now.strftime("%H:%M")
        
        # start時刻を生成（endからdurationMinを差し引く）
        start_dt = now - timedelta(minutes=int(duration_min))
        start_time = start_dt.strftime("%H:%M")
        
        # ID生成規則: YYYYMMDD-HHMMSS-{task}
        id_timestamp = now.strftime("%Y%m%d-%H%M%S")
        session_id = f"{id_timestamp}-{task}"
        
        # 作物を自動決定
        crop = CROP_MAP.get(field, "共通")
        
        # 新セッションを作成
        new_session = {
            "id": session_id,
            "start": start_time,
            "end": end_time,
            "task": task,
            "field": field,
            "crop": crop,
            "worker": worker,
            "notes": notes
        }
        
        # ターゲット日付に追記
        if target_date not in sessions:
            sessions[target_date] = []
        sessions[target_date].append(new_session)
        
        # Gistを更新
        _update_gist(gist, sessions)
        
        return jsonify({
            "status": "ok",
            "message": "登録しました"
        })
        
    except ValueError as e:
        return jsonify({"status": "error", "message": str(e)}), 500
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)