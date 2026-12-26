#!/usr/bin/env python3
"""Hunt Sentinel — a personal triage agent that lives on a Fly.io Sprite.

It watches its owner's open GitHub pull requests and issues through a
Sprites *connector* (the GitHub token never enters the Sprite), scores
what needs attention first, and serves a daily action brief.

Stdlib only, so it runs on a fresh Sprite with zero installs.
"""
import json
import os
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = int(os.environ.get("PORT", "8080"))
GITHUB_USER = os.environ.get("GITHUB_USER", "imozza")
STATE_FILE = Path(os.environ.get("STATE_FILE", "state.json"))
PUBLIC_API = "https://api.github.com"


# ---------------------------------------------------------------- connector
def discover_connector_gateway():
    """Return the GitHub connector gateway base URL, or None.

    Order: explicit env override, then `sprite-env connectors find github`
    (Sprites 2). The gateway injects the credential; we send no token.
    """
    env = os.environ.get("GITHUB_CONNECTOR_GATEWAY")
    if env:
        return env.rstrip("/")
    try:
        out = subprocess.run(
            ["sprite-env", "connectors", "find", "github"],
            capture_output=True, text=True, timeout=10,
        )
        data = json.loads(out.stdout)
        if data.get("match") == "connected":
            url = (data.get("connector") or {}).get("gateway_base_url")
            if url:
                return url.rstrip("/")
    except Exception:
        pass
    return None


def github_get(base, path):
    req = urllib.request.Request(
        base + path,
        headers={"Accept": "application/vnd.github+json",
                 "User-Agent": "hunt-sentinel-sprite"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode())


# ------------------------------------------------------------------- triage
def parse_ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def score_item(item, now=None):
    """Higher = needs attention sooner. Deterministic and explainable."""
    now = now or datetime.now(timezone.utc)
    reasons = []
    score = 0
    updated = parse_ts(item["updated_at"])
    created = parse_ts(item["created_at"])
    stale_days = (now - updated).days
    age_days = (now - created).days
    if item.get("draft"):
        score -= 20
        reasons.append("draft — masih dikerjakan")
    if stale_days >= 14:
        score += 40
        reasons.append(f"tidak ada update {stale_days} hari")
    elif stale_days >= 7:
        score += 25
        reasons.append(f"sepi {stale_days} hari")
    elif stale_days >= 3:
        score += 10
        reasons.append(f"belum bergerak {stale_days} hari")
    if age_days >= 30:
        score += 15
        reasons.append(f"sudah terbuka {age_days} hari")
    comments = item.get("comments", 0)
    if comments >= 5:
        score += 15
        reasons.append(f"{comments} komentar — diskusi aktif")
    elif comments == 0 and stale_days >= 3:
        score += 10
        reasons.append("belum ada komentar sama sekali")
    labels = [l.get("name", "").lower() for l in item.get("labels", [])]
    if any("changes" in l or "needs" in l for l in labels):
        score += 30
        reasons.append("label meminta perubahan")
    if not reasons:
        reasons.append("bergerak normal, pantau saja")
    return score, reasons


def build_brief(items, source, now=None):
    now = now or datetime.now(timezone.utc)
    snoozed = load_state().get("snoozed", {})
    ranked = []
    for item in items:
        score, reasons = score_item(item, now)
        ranked.append({
            "title": item["title"],
            "url": item["html_url"],
            "repo": item.get("repository_url", "").split("/repos/")[-1],
            "kind": "PR" if "pull_request" in item else "Issue",
            "draft": bool(item.get("draft")),
            "comments": item.get("comments", 0),
            "updated_at": item["updated_at"],
            "score": score,
            "reasons": reasons,
            "snoozed": item["html_url"] in snoozed,
        })
    ranked.sort(key=lambda r: (r["snoozed"], -r["score"]))
    urgent = [r for r in ranked if r["score"] >= 40 and not r["snoozed"]]
    return {
        "generated_at": now.isoformat(),
        "source": source,
        "total_open": len(ranked),
        "urgent": len(urgent),
        "items": ranked,
    }


def fetch_brief():
    gateway = discover_connector_gateway()
    base = gateway or PUBLIC_API
    source = ("Sprites connector (GitHub) — token tidak pernah masuk Sprite"
              if gateway else "GitHub public API (connector belum terhubung)")
    query = urllib.parse.quote(f"author:{GITHUB_USER} state:open")
    data = github_get(base, f"/search/issues?q={query}&per_page=50&sort=updated")
    return build_brief(data.get("items", []), source)


# -------------------------------------------------------------------- state
def load_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2))


# ----------------------------------------------------------------------- UI
PAGE = """<!doctype html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hunt Sentinel — agent di Sprite</title><style>
body{font-family:ui-monospace,monospace;background:#123524;color:#fff8e7;margin:0;
background-image:repeating-linear-gradient(45deg,#123524 0 28px,#7a1f1f 28px 36px,#123524 36px 64px)}
main{max-width:860px;margin:24px auto;background:#fff8e7;color:#222;border:6px dashed #c0392b;
border-radius:18px;padding:24px}
h1{margin:0}.sub{color:#555}.urgent{color:#c0392b;font-weight:bold}
.card{border:2px solid #123524;border-radius:12px;padding:12px;margin:10px 0;background:#fff}
.score{float:right;background:#c0392b;color:#fff;border-radius:999px;padding:2px 10px}
a{color:#7a1f1f}button{cursor:pointer}
</style></head><body><main>
<h1>🎄 Hunt Sentinel</h1>
<p class="sub">Personal agent yang tinggal di Fly.io Sprite dan menjaga antrean
PR/issue GitHub lewat Sprites connector — token GitHub tidak pernah masuk Sprite.</p>
<p id="meta">Memuat brief…</p><div id="list"></div>
<script>
fetch('/api/brief').then(r=>r.json()).then(b=>{
 document.getElementById('meta').innerHTML =
  'Sumber: '+b.source+'<br>'+b.total_open+' item terbuka · '+
  '<span class="urgent">'+b.urgent+' butuh perhatian duluan</span>';
 document.getElementById('list').innerHTML = b.items.map(i=>
  '<div class="card"><span class="score">'+i.score+'</span>'+
  '<b>['+i.kind+']</b> <a href="'+i.url+'">'+i.title+'</a><br>'+
  '<small>'+i.repo+' · update '+i.updated_at.slice(0,10)+
  (i.snoozed?' · di-snooze':'')+'</small><br>'+i.reasons.join('; ')+
  ' <button onclick="snooze(\\''+i.url+'\\')">snooze</button></div>').join('')
  || '<p>Antrean kosong. 🎉</p>';
}).catch(e=>{document.getElementById('meta').textContent='Gagal memuat: '+e});
function snooze(url){fetch('/api/snooze',{method:'POST',
 headers:{'Content-Type':'application/json'},body:JSON.stringify({url})})
 .then(()=>location.reload())}
</script></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, json.dumps({"ok": True, "agent": "hunt-sentinel"}))
        elif self.path == "/api/brief":
            try:
                self._send(200, json.dumps(fetch_brief()))
            except Exception as exc:  # surface, never fake a brief
                self._send(502, json.dumps({"error": str(exc)}))
        elif self.path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        if self.path != "/api/snooze":
            self._send(404, json.dumps({"error": "not found"}))
            return
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        state = load_state()
        state.setdefault("snoozed", {})[payload.get("url", "")] = \
            datetime.now(timezone.utc).isoformat()
        save_state(state)
        self._send(200, json.dumps({"ok": True}))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Hunt Sentinel listening on :{PORT} for @{GITHUB_USER}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
