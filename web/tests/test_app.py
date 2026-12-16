"""Check the status page without starting an API server."""

from io import BytesIO
from unittest.mock import call, patch

import pytest
import requests

from web.app import create_app


def api_response(status, body):
    """Exercise Requests JSON parsing on the supplied bytes."""
    response = requests.Response()
    response.status_code = status
    response.raw = BytesIO(body)
    return response


@pytest.fixture(name="client")
def client_fixture():
    """Use Flask's in-process web client."""
    return create_app(secret_key="status-test").test_client()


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
    client = create_app(secret_key="status-test").test_client()
    get.side_effect = [
        api_response(200, b'{"status":"ok"}'),
        api_response(200, b'{"ready":true}'),
    ]
    response = client.get("/status")
    assert response.status_code == 200
    assert b"Backend API: Connected" in response.data
    assert b"Database: Ready" in response.data
    assert get.call_args_list == [
        call(expected_url, timeout=2, allow_redirects=False),
        call(
            expected_url.replace("/health", "/ready"), timeout=2, allow_redirects=False
        ),
    ]


@pytest.mark.parametrize("error", [requests.ConnectionError, requests.Timeout])
@patch("web.app.requests.get")
def test_unreachable(get, client, error):
    """Connection failures leave the page usable."""
    get.side_effect = error
    response = client.get("/status")
    assert response.status_code == 200
    assert b"Backend API: Unavailable" in response.data
    assert b"Database: Unknown" in response.data
    get.assert_called_once()


@pytest.mark.parametrize(
    "status, body",
    [(503, b'{"status":"ok"}'), (200, b'{"status":"down"}'), (200, b"not JSON")],
)
@patch("web.app.requests.get")
def test_unexpected_response(get, client, status, body):
    """Only a successful response with the expected JSON is healthy."""
    get.return_value = api_response(status, body)
    page = client.get("/status").data
    assert b"Backend API: Unavailable" in page
    assert b"Database: Unknown" in page
    get.assert_called_once()


@patch("web.app.requests.get")
def test_database_recovery(get, client):
    """An outage changes readiness alone and refresh detects recovery."""
    get.side_effect = [
        api_response(200, b'{"status":"ok"}'),
        api_response(503, b'{"ready":false}'),
        api_response(200, b'{"status":"ok"}'),
        api_response(200, b'{"ready":true}'),
    ]
    outage = client.get("/status").data
    assert b"Backend API: Connected" in outage
    assert b"Database: Unavailable" in outage
    assert b"Database: Ready" in client.get("/status").data


@pytest.mark.parametrize(
    "result",
    [
        requests.Timeout(),
        api_response(200, b"not JSON"),
        api_response(503, b'{"ready":true}'),
        api_response(200, b'{"ready":false}'),
        api_response(200, b'{"ready":1}'),
        api_response(503, b'{"ready":0}'),
        api_response(200, b"[]"),
    ],
)
@patch("web.app.requests.get")
def test_uncertain_readiness(get, client, result):
    """A missing or inconsistent signal cannot establish database state."""
    get.side_effect = [api_response(200, b'{"status":"ok"}'), result]
    page = client.get("/status").data
    assert b"Backend API: Connected" in page
    assert b"Database: Unknown" in page


@patch("web.app.requests.get")
def test_web_health(get, client):
    """The container can check web liveness while the API is offline."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}
    get.assert_not_called()
