"""Check committed transcript versions without printing their contents."""

import json
import os
import re
import runpy
import subprocess
import sys


def git(*args):
    """Return raw Git output without logging transcript contents."""
    return subprocess.check_output(["git", *args])


# Outside developer context, marker names also occur in test code and prose.
# Recognize actual delimiter lines and references to dated memory files.
MEMORY_EVIDENCE = re.compile(
    r"^[ \t=]*MEMORY_SUMMARY (?:BEGINS|ENDS)[ \t=\r]*$"
    r"|/rollout_summaries/\d{4}-"
    r"""|^[^"'\n]*?(?:^|[ \t]|=["'])rollout_summaries/\d{4}-""",
    re.MULTILINE,
)


def contains_memory(value):
    """Inspect nested message parts, events and tool results without logging them."""
    if isinstance(value, dict):
        if value.get("role") == "developer" and re.search(
            r"rollout_summaries/\d{4}-|MEMORY_SUMMARY (?:BEGINS|ENDS)",
            str(value.get("content")),
        ):
            return True
        return any(contains_memory(item) for item in value.values())
    if isinstance(value, list):
        return any(contains_memory(item) for item in value)
    return isinstance(value, str) and MEMORY_EVIDENCE.search(value) is not None


def review(tip, previous, remote):
    """Check each outgoing transcript version before requiring human review."""
    exclude = [f"^{previous}"] if previous else ["--not", f"--remotes={remote}"]
    objects = git("rev-list", "--objects", tip, *exclude, "--", "ai/transcripts")
    redact = runpy.run_path(".automations/save-transcript.py")["redact"]
    for entry in objects.splitlines():
        oid, _, path = entry.partition(b" ")
        if not path.endswith((b".jsonl", b".json")):
            continue
        content = git("cat-file", "blob", oid).decode()
        # The instructor's patterns can match an already masked value.
        if redact(content, {"redacted": 0}) != content:
            sys.exit(
                f"Possible secret in transcript blob {oid.decode()}. Push stopped."
            )
        if path.endswith(b".jsonl"):
            for line in content.split("\n"):
                if not line:
                    continue
                if contains_memory(json.loads(line)):
                    sys.exit(
                        f"Review private memory in blob {oid.decode()}. Push stopped."
                    )
    if os.environ.get("RUNITBACK_REVIEWED_HEAD") != tip:
        sys.exit(
            "Review outgoing commits for privacy, then set "
            f"RUNITBACK_REVIEWED_HEAD={tip} for this push."
        )


if __name__ == "__main__":
    review(*sys.argv[1:])
