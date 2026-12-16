"""Evaluate synthetic argument lists without executing Git operations."""

import json
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("codex"), reason="Requires the Codex CLI")
@pytest.mark.parametrize(
    "arguments, forbidden",
    [
        ("push -f origin topic", True),
        ("push --force-with-lease", True),
        ("push origin -u --mirror", True),
        ("push origin -f topic", True),
        ("push -u --force-with-lease origin topic", True),
        ("push --set-upstream origin --force topic", True),
        ("push origin --no-verify topic", True),
        ("pull origin --rebase", True),
        ("pull --rebase origin", True),
        ("push origin brian/feature", False),
        ("push -u origin brian/feature", False),
        ("pull --no-rebase origin main", False),
    ],
)
def test_course_rules(arguments, forbidden):
    """Check both alternate option positions and ordinary feature work."""
    output = subprocess.check_output(
        [
            "codex",
            "execpolicy",
            "check",
            "--rules",
            ".codex/rules/course.rules",
            "--",
            "git",
            *arguments.split(),
        ],
        text=True,
    )
    assert (json.loads(output).get("decision") == "forbidden") == forbidden
