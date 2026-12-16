"""Regression checks for the team's pre-push privacy review."""

import json
import runpy

import pytest


@pytest.mark.parametrize(
    "text, expected",
    [
        ("MEMORY_SUMMARY BEGINS", "Review private memory"),
        ("MEMORY_SUMMARY ENDS", "Review private memory"),
        ("rollout_summaries/2026-01-01", "Review private memory"),
        ("ghp_" + "X" * 36, "Possible secret"),
        ("MONGO_PASSWORD=[REDACTED]", "Review outgoing commits"),
    ],
)
def test_previous_version(monkeypatch, text, expected):
    """A clean final version must not hide an earlier private blob."""
    review = runpy.run_path(".githooks/privacy-review.py")["review"]

    def git(*args):
        if args[0] == "rev-list":
            return b"new ai/transcripts/a.jsonl\nold ai/transcripts/a.jsonl"
        content = text if args[2] == b"old" else "safe"
        return json.dumps(
            {"payload": {"role": "developer", "content": content}}
        ).encode()

    monkeypatch.setitem(review.__globals__, "git", git)
    monkeypatch.delenv("RUNITBACK_REVIEWED_HEAD", raising=False)
    with pytest.raises(SystemExit, match=expected):
        review("tip", "previous", "origin")
