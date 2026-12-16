"""Check the status page without starting an API server."""

from io import BytesIO
from unittest.mock import patch

import pytest
import requests

from web.app import create_app


@pytest.fixture(name="client")
def client_fixture():
    """Use Flask's in-process web client."""
    return create_app().test_client()


@pytest.mark.parametrize(
    "base_url, expected_url",
    [
        (None, "http://127.0.0.1:5002/api/health"),
        ("http://api:8080", "http://api:8080/api/health"),
        ("http://api:8080/", "http://api:8080/api/health"),
    ],
)
@patch("web.app.requests.get")
def test_connected(get, monkeypatch, base_url, expected_url):
    """Check the actual request URL for both default and configured servers."""
    if base_url is None:
        monkeypatch.delenv("API_URL", raising=False)
    else:
        monkeypatch.setenv("API_URL", base_url)
    client = create_app().test_client()
    get.return_value.status_code = 200
    get.return_value.json.return_value = {"status": "ok"}
    response = client.get("/")
    assert response.status_code == 200
    assert b"Backend API: Connected" in response.data
    get.assert_called_once_with(expected_url, timeout=2, allow_redirects=False)


@pytest.mark.parametrize("error", [requests.ConnectionError, requests.Timeout])
@patch("web.app.requests.get")
def test_unreachable(get, client, error):
    """Connection failures leave the page usable."""
    get.side_effect = error
    response = client.get("/")
    assert response.status_code == 200
    assert b"Backend API: Unavailable" in response.data


@pytest.mark.parametrize(
    "status, body",
    [(503, b'{"status":"ok"}'), (200, b'{"status":"down"}'), (200, b"not JSON")],
)
@patch("web.app.requests.get")
def test_unexpected_response(get, client, status, body):
    """Only a successful response with the expected JSON is healthy."""
    response = requests.Response()
    response.status_code = status
    response.raw = BytesIO(body)
    get.return_value = response
    assert b"Backend API: Unavailable" in client.get("/").data


@patch("web.app.requests.get")
def test_web_health(get, client):
    """The container can check web liveness while the API is offline."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    get.assert_not_called()
