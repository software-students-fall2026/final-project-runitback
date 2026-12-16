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
                payload = json.loads(line).get("payload")
                if not isinstance(payload, dict) or payload.get("role") != "developer":
                    continue
                context = str(payload.get("content"))
                if re.search(
                    r"rollout_summaries/\d{4}-|MEMORY_SUMMARY (?:BEGINS|ENDS)",
                    context,
                ):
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
