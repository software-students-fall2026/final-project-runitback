"""API health contract."""

from api.app import create_app


def test_health():
    """The web app expects a successful JSON health response."""
    response = create_app().test_client().get("/api/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
