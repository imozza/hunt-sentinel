# 🎄 Hunt Sentinel

A personal agent that lives on a [Fly.io Sprite](https://fly.io/sprites) and
guards its owner's GitHub queue. It reads open pull requests and issues
through a **Sprites connector**, so the GitHub token never enters the Sprite,
scores what needs attention first (stale, silent, changes-requested), and
serves a daily action brief in Indonesian. Snoozes persist on the Sprite's
disk, so the agent remembers between sessions.

Built during Fly.io Hack-mas 2026 (26 Dec 2026 – 1 Jan 2027). Stdlib-only
Python: no installs, no model bill, runs happily inside the $1 free credit.

## Run it on a Sprite

1. Create a Sprite: `fly sprites create --skip-console hunt-sentinel`
2. In the Fly.io dashboard, open your organization → **Connectors** →
   **Add connection** → **GitHub** (OAuth, read-only scopes are enough).
   On the connector's detail page, grant access to Sprites whose name starts
   with `hunt-sentinel`, then **Save**.
3. Copy this folder into the Sprite and start it as a service on port 8080:
   `python3 server.py` (set `GITHUB_USER` to your GitHub username).
4. Open the Sprite's HTTPS URL. The brief header shows whether it is reading
   through the connector or the public API fallback.

The agent discovers the connector itself via
`sprite-env connectors find github` and calls `connector.gateway_base_url`
with no `Authorization` header — the gateway attaches the credential.

## Endpoints

- `GET /` — the (gloriously tacky sweater) brief page
- `GET /api/brief` — ranked JSON brief with per-item reasons
- `POST /api/snooze` — `{"url": "..."}` snoozes an item, persisted to disk
- `GET /health` — liveness

## Tests

`python3 -m pytest tests/` (triage scoring + ranking).
