"""Check a sanitized web deployment summary against independent expectations."""

import argparse
import json
import re
import sys
from pathlib import Path


def unique_object(pairs):
    """Reject ambiguous JSON instead of accepting the last value."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def verify(summary, args):
    """Return the first failed check, or None on success."""
    fields = {"service", "image", "phase", "status", "ready", "rollback_image"}
    if not isinstance(summary, dict) or set(summary) != fields:
        return "expected exactly the documented summary fields"

    rollback = f"{args.repository}:{args.rollback_sha}"
    release = f"{args.repository}:{args.sha}"
    target = rollback if args.target == "rollback" else release
    expected = {
        "service": args.service,
        "image": target,
        "rollback_image": rollback,
        "phase": "ACTIVE",
    }
    for field, value in expected.items():
        if summary[field] != value:
            return f"unexpected {field}"
    if not isinstance(summary["status"], int) or summary["status"] != 200:
        return "expected readiness HTTP status 200"
    if summary["ready"] is not True:
        return "expected readiness boolean true"
    return None


def main(argv=None):
    """Validate the expected target before reading local evidence."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("summary", type=Path)
    parser.add_argument("--repository", required=True, metavar="NAMESPACE/NAME")
    parser.add_argument("--service", required=True)
    parser.add_argument("--sha", required=True, help="release commit")
    parser.add_argument("--rollback-sha", required=True, help="known-good commit")
    parser.add_argument("--target", choices=("release", "rollback"), default="release")
    args = parser.parse_args(argv)

    if not re.fullmatch(
        r"[a-z0-9]+(?:-[a-z0-9]+)*/[a-z0-9]+(?:(?:[.]|__?|-+)[a-z0-9]+)*",
        args.repository,
    ):
        parser.error("expected a lowercase Docker Hub namespace/name")
    if not re.fullmatch(r"[a-z0-9]+(?:-+[a-z0-9]+)*", args.service):
        parser.error("expected a lowercase service name")
    if not all(
        re.fullmatch(r"[0-9a-fA-F]{40}", sha) for sha in (args.sha, args.rollback_sha)
    ):
        parser.error("both commits must be 40 hexadecimal characters")
    if "0" * 40 in (args.sha, args.rollback_sha):
        parser.error("an all-zero commit does not exist")
    if args.sha.lower() == args.rollback_sha.lower():
        parser.error("rollback commit must differ from release")

    try:
        summary = json.loads(
            args.summary.read_text(encoding="utf-8"), object_pairs_hook=unique_object
        )
    except (OSError, ValueError, RecursionError):
        parser.error("cannot read unique-key UTF-8 JSON summary")

    failure = verify(summary, args)
    if failure:
        print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    print(f"PASS: {args.target} evidence matches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
