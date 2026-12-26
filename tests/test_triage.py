import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from server import build_brief, score_item

NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)


def item(**over):
    base = {
        "title": "Fix thing",
        "html_url": "https://github.com/acme/x/pull/1",
        "repository_url": "https://api.github.com/repos/acme/x",
        "pull_request": {},
        "created_at": "2026-12-20T00:00:00Z",
        "updated_at": "2026-12-25T00:00:00Z",
        "comments": 1,
        "labels": [],
    }
    base.update(over)
    return base


def test_stale_silent_pr_scores_high():
    score, reasons = score_item(
        item(created_at="2026-11-01T00:00:00Z",
             updated_at="2026-12-01T00:00:00Z", comments=0), NOW)
    assert score >= 40, (score, reasons)


def test_fresh_draft_scores_low():
    score, _ = score_item(item(draft=True), NOW)
    assert score < 0


def test_brief_ranks_urgent_first():
    brief = build_brief([
        item(title="fresh"),
        item(title="stale", html_url="https://github.com/acme/x/pull/2",
             created_at="2026-11-01T00:00:00Z",
             updated_at="2026-12-01T00:00:00Z", comments=0),
    ], "test", NOW)
    assert brief["items"][0]["title"] == "stale"
    assert brief["urgent"] == 1
    assert brief["total_open"] == 2
