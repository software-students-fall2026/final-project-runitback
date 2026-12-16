"""Exercise the hook with synthetic ref updates, never a real push."""

import os
import subprocess

import pytest


@pytest.fixture(name="run_hook")
def hook_runner(tmp_path, monkeypatch):
    """Model a reviewed fast-forward with no outgoing transcripts."""
    git = tmp_path / "git"
    git.write_text(
        "#!/bin/sh\n"
        'case "$1" in\n'
        '  merge-base) test "$3" = old ;;\n'
        "  rev-list) exit 0 ;;\n"
        "  *) exit 1 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    git.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("RUNITBACK_REVIEWED_HEAD", "synthetic-tip")

    def run(destination, previous="old"):
        return subprocess.run(
            [".githooks/pre-push", "origin"],
            input=(
                f"refs/heads/brian/test synthetic-tip refs/heads/{destination} "
                f"{previous}\n"
            ),
            text=True,
            capture_output=True,
            check=False,
        )

    return run


@pytest.mark.parametrize("branch", ["main", "master"])
@pytest.mark.parametrize("previous", ["old", "0" * 40])
def test_protected_destination(run_hook, branch, previous):
    """Reject both creation and fast-forward of a protected branch."""
    result = run_hook(branch, previous)
    assert result.returncode != 0
    assert f"refs/heads/{branch}" in result.stderr


def test_feature_destination(run_hook, monkeypatch):
    """Keep the fast-forward and human confirmation requirements."""
    assert run_hook("brian/main").returncode == 0
    assert run_hook("brian/test", "diverged").returncode != 0
    monkeypatch.delenv("RUNITBACK_REVIEWED_HEAD")
    assert "Review outgoing commits" in run_hook("brian/test").stderr
