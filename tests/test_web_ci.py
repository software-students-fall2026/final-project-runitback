"""Keep web delivery behind successful checks and explicit production opt-in."""

from pathlib import Path

WORKFLOWS = Path(".github/workflows")
ON_MAIN = "if: github.event_name == 'push' && github.ref == 'refs/heads/main'"


def test_web_release_gates():
    """Only the release job can reach credentials, after every check on main."""
    workflow = (WORKFLOWS / "web-ci-cd.yml").read_text(encoding="utf-8")
    checks, release = workflow.split("\n  release:\n")
    validation, build = checks.split("\n  build:\n")
    for event in ("pull_request", "push"):
        assert f"  {event}:\n    branches: [main]" in validation
    assert "continue-on-error" not in workflow
    assert "secrets." not in checks
    assert "docker push" not in checks
    assert "--fail-under=80" in validation
    assert "needs: validate" in build
    assert build.index("sh tests/check_web_image.sh") < build.index("docker save")
    assert build.count(ON_MAIN) == 2
    assert "needs: build" in release and ON_MAIN in release
    assert "uses: ./.github/workflows/release.yml" in release
    assert "service: web\n" in release


def test_shared_release_steps():
    """Publish the tested image as it is. Deploy only after explicit opt-in."""
    workflow = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    publish, deploy = workflow.split("\n  deploy:\n")
    # Nothing but another workflow can start a release.
    assert "\non:\n  workflow_call:\n    inputs:" in publish
    assert "docker build" not in workflow and "continue-on-error" not in workflow
    assert publish.index("docker load") < publish.index("docker push")
    assert "DIGITALOCEAN_ACCESS_TOKEN }}" not in publish
    assert "needs: publish" in deploy
    assert "if: vars.DEPLOY_ENABLED == 'true'" in deploy
    assert "environment: production" in deploy
    # Separate queues would let one service's release undo the other's tag.
    assert "group: production\n      cancel-in-progress: false" in deploy
    assert deploy.count("if: steps.main.outputs.newest == github.sha") == 2


def test_app_uses_the_published_images():
    """The app, the workflow and the release script must name the same images."""
    app = Path("deploy/app.yaml").read_text(encoding="utf-8")
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "PUBLISHED: yash9798/runitback-${{ inputs.service }}" in release
    assert 'deploy.release "$SERVICE" yash9798 "$GITHUB_SHA"' in release
    for service in ("web", "api"):
        assert f"  - name: {service}\n" in app
        assert f"registry: yash9798\n      repository: runitback-{service}\n" in app
    # Only web is public, and no secret has a value here.
    assert app.count("component:") == 1 and "name: web\nservices:" in app
    assert "type: SECRET" not in app and "mongodb" not in app
