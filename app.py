import os, requests
from flask import Flask, request, redirect, session, Response, render_template_string, abort, url_for

APP_SECRET        = os.getenv("SECRET_KEY", "change-me")
MAIN_API_BASE     = os.getenv("MAIN_API_BASE", "https://your-main-app.onrender.com")
ADMIN_TOKEN       = os.getenv("ADMIN_TOKEN", "")
ADMIN_UI_PASSWORD = os.getenv("ADMIN_UI_PASSWORD", "")

# Whitelisted tables to expose
WHITELIST_TABLES = [
    "users", "sessions", "transcripts", "transcript_messages", "user_profiles", "memories"
]

app = Flask(__name__)
app.secret_key = APP_SECRET

TEMPLATE = """
<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DTI Admin Console</title>
<style>
  body{font-family:system-ui,Segoe UI,Arial,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;}
  h1{margin-top:0}
  form{border:1px solid #ddd;border-radius:10px;padding:1rem;margin:1rem 0;background:#fff}
  label{display:block;margin:.5rem 0 .25rem}
  input,select{padding:.5rem;border:1px solid #bbb;border-radius:8px;width:100%;max-width:420px}
  .row{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap}
  button{padding:.6rem 1rem;border:0;border-radius:8px;background:#111;color:#fff;cursor:pointer}
  .muted{color:#666}
</style>
</head><body>
  {% if not session.get('authed') %}
    <h1>Admin Console</h1>
    <form method="post" action="{{ url_for('login') }}">
      <label>Admin password</label>
      <input type="password" name="password" required />
      <div style="margin-top:.75rem"><button type="submit">Sign in</button></div>
    </form>
    <p class="muted">This console talks to the main app's /admin endpoints using a server-side token.</p>
  {% else %}
    <div class="row" style="justify-content:space-between">
      <h1>Admin Console</h1>
      <form method="post" action="{{ url_for('logout') }}"><button>Sign out</button></form>
    </div>

    <form method="get" action="{{ url_for('download_all_csv') }}">
      <h3>Export all tables</h3>
      <div style="margin-top:.75rem"><button type="submit">Download all_tables.csv</button></div>
      <p class="muted">Includes every whitelisted table in one file.</p>
    </form>


    <form method="get" action="{{ url_for('download_usage_csv') }}">
      <h3>Monthly usage</h3>
      <label>Month (YYYY-MM)</label>
      <input type="text" name="month" placeholder="2025-08" />
      <label>User ID (optional)</label>
      <input type="text" name="user_id" placeholder="(all users)" />
      <div style="margin-top:.75rem">
        <button type="submit">Download usage.csv</button>
      </div>
      <p class="muted">Streams CSV of token_input, token_output, token_total grouped by user.</p>
    </form>

    <form method="get" action="{{ url_for('download_transcript_csv') }}">
      <h3>Export one transcript</h3>
      <label>Transcript ID</label>
      <input type="text" name="tid" required />
      <div style="margin-top:.75rem"><button type="submit">Download transcript.csv</button></div>
    </form>

    <form method="get" action="{{ url_for('download_table_csv') }}">
      <h3>Export table (whitelisted)</h3>
      <label>Table</label>
      <select name="name">
        {% for t in tables %}
          <option value="{{t}}">{{t}}</option>
        {% endfor %}
      </select>
      <div class="row" style="margin-top:.5rem">
        <div>
          <label>Limit</label>
          <input type="number" name="limit" value="50000" />
        </div>
        <div>
          <label>Offset</label>
          <input type="number" name="offset" value="0" />
        </div>
      </div>
      <div style="margin-top:.75rem"><button type="submit">Download table.csv</button></div>
      <p class="muted">Large tables? Use limit/offset to page.</p>
    </form>
  {% endif %}
</body></html>
"""

@app.route("/", methods=["GET"])
def home():
    return render_template_string(TEMPLATE, tables=WHITELIST_TABLES)

@app.post("/login")
def login():
    if not ADMIN_UI_PASSWORD:
        abort(500, "ADMIN_UI_PASSWORD missing")
    if request.form.get("password") == ADMIN_UI_PASSWORD:
        session["authed"] = True
        return redirect(url_for("home"))
    return "Unauthorized", 401

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

def _authed():
    if not session.get("authed"):
        abort(401)

# in app.py, replace _forward_csv body with try/except:
def _forward_csv(path, params):
    if not ADMIN_TOKEN or not MAIN_API_BASE:
        abort(500, "ADMIN_TOKEN or MAIN_API_BASE not configured")
    url = f"{MAIN_API_BASE.rstrip('/')}{path}"
    try:
        with requests.get(
            url, params=params,
            headers={"X-Admin-Token": ADMIN_TOKEN},
            stream=True, timeout=30
        ) as r:
            if r.status_code != 200:
                abort(r.status_code, f"Upstream {url} returned {r.status_code}: {r.text[:400]}")
            headers = {"Content-Disposition": f'attachment; filename="{params.get("download_as","export.csv")}"'}
            return Response(r.iter_content(chunk_size=8192), headers=headers, mimetype="text/csv")
    except requests.RequestException as e:
        abort(502, f"Could not reach MAIN_API_BASE: {e}")

@app.get("/download/all.csv")
def download_all_csv():
    _authed()
    return _forward_csv("/admin/export-all.csv", {"download_as": "all_tables.csv"})

@app.get("/download/usage.csv")
def download_usage_csv():
    _authed()
    month = request.args.get("month", "")
    user_id = request.args.get("user_id", "")
    params = {"format": "csv"}
    if month: params["month"] = month
    if user_id: params["user_id"] = user_id
    params["download_as"] = "usage.csv"
    return _forward_csv("/admin/usage/month", params)

@app.get("/download/transcript.csv")
def download_transcript_csv():
    _authed()
    tid = request.args.get("tid", "").strip()
    if not tid: abort(400, "tid required")
    params = {"download_as": f"transcript_{tid}.csv"}
    return _forward_csv(f"/admin/transcript/{tid}/export.csv", params)

@app.get("/download/table.csv")
def download_table_csv():
    _authed()
    name = request.args.get("name", "")
    if name not in WHITELIST_TABLES:
        abort(400, "Unknown table")
    limit = request.args.get("limit", "50000")
    offset = request.args.get("offset", "0")
    params = {"limit": limit, "offset": offset, "download_as": f"{name}.csv"}
    return _forward_csv(f"/admin/export/table/{name}.csv", params)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5001")))
