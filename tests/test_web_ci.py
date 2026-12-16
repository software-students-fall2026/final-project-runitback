"""Keep web delivery behind successful checks and explicit production opt-in."""

from pathlib import Path

WORKFLOW = Path(".github/workflows/web-ci-cd.yml")


def test_web_release_gates():
    """Only the production job can access deployment settings and publish."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    checks, deployment = workflow.split("\n  deploy:\n")
    validation, build = checks.split("\n  build:\n")
    for event in ("pull_request", "push"):
        assert f"  {event}:\n    branches: [main]" in validation
    assert "continue-on-error" not in workflow
    assert "secrets." not in checks
    assert "docker push" not in checks
    assert "--fail-under=80" in validation
    assert "needs: validate" in build
    assert "needs: build" in deployment
    assert "environment: production" in deployment
    assert (
        "if: vars.WEB_DEPLOY_ENABLED == 'true' && github.event_name == 'push' "
        "&& github.ref == 'refs/heads/main'"
    ) in deployment
    assert build.index("sh tests/check_web_image.sh") < build.index("docker save")
    assert "docker build" not in deployment
    assert deployment.index("docker load") < deployment.index("docker push")
