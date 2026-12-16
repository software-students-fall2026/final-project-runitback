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
    check_history(monkeypatch, {"role": "developer", "content": text}, expected)


@pytest.mark.parametrize(
    "payload",
    [
        {"role": "user", "content": [{"text": "MEMORY_SUMMARY BEGINS"}]},
        {"role": "assistant", "content": "shortened\nMEMORY_SUMMARY ENDS"},
        {"type": "user_message", "message": "===== MEMORY_SUMMARY ENDS ====="},
        {"type": "function_call_output", "output": "MEMORY_SUMMARY BEGINS"},
        {
            "type": "custom_tool_call_output",
            "output": [{"text": "MEMORY_SUMMARY ENDS"}],
        },
        {"output": 'file="rollout_summaries/2026-01-01-note.md"'},
        {"item": {"output": "see rollout_summaries/2026-01-01-note.md"}},
    ],
)
def test_memory_outside_developer_messages(monkeypatch, payload):
    """The recorder also retains nested messages and tool results."""
    check_history(monkeypatch, payload, "Review private memory")


@pytest.mark.parametrize(
    "text",
    [
        "The tests cover MEMORY_SUMMARY BEGINS and MEMORY_SUMMARY ENDS.",
        'assert marker == "MEMORY_SUMMARY ENDS"',
        'dummy("rollout_summaries/2026-01-01")',
        '{"output": "see rollout_summaries/2026-01-01-note.md"}',
    ],
)
def test_project_evidence(monkeypatch, text):
    """Retain discussion and quoted test literals for human inspection."""
    check_history(monkeypatch, {"output": text}, "Review outgoing commits")


def check_history(monkeypatch, payload, expected):
    """Present a safe tip and an older transcript to the real scanner."""
    review = runpy.run_path(".githooks/privacy-review.py")["review"]

    def git(*args):
        if args[0] == "rev-list":
            return b"new ai/transcripts/a.jsonl\nold ai/transcripts/a.jsonl"
        record = {"payload": payload if args[2] == b"old" else {"content": "safe"}}
        return json.dumps(record).encode()

    monkeypatch.setitem(review.__globals__, "git", git)
    monkeypatch.delenv("RUNITBACK_REVIEWED_HEAD", raising=False)
    with pytest.raises(SystemExit, match=expected):
        review("tip", "previous", "origin")
