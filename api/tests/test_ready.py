"""Exercise the database boundary without needing a running MongoDB."""

from unittest.mock import patch

from pymongo.errors import ServerSelectionTimeoutError

from api.app import create_app


@patch("api.app.MongoClient")
def test_readiness_rechecks_database(client, monkeypatch):
    """An outage affects readiness alone and recovery needs no restart."""
    monkeypatch.setenv("MONGO_URI", "mongodb://mongo:27017")
    monkeypatch.setenv("MONGO_DBNAME", "test_group")
    app = create_app()
    client.assert_called_once_with(
        "mongodb://mongo:27017", connect=False, timeoutMS=1500
    )
    database = client.return_value["test_group"]
    assert app.extensions["mongo"] is database
    ping = database.command
    ping.side_effect = [ServerSelectionTimeoutError("internal detail"), {"ok": 1}]
    http = app.test_client()
    health = http.get("/api/health")
    assert health.status_code == 200
    ping.assert_not_called()

    unavailable = http.get("/api/ready")
    assert unavailable.status_code == 503
    assert unavailable.get_json() == {"ready": False}
    assert unavailable.cache_control.no_store

    restored = http.get("/api/ready")
    assert restored.status_code == 200
    assert restored.get_json() == {"ready": True}
    assert restored.cache_control.no_store
    assert ping.call_count == 2
    ping.assert_called_with("ping")
