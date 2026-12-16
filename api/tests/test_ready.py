"""Exercise the database boundary without needing a running MongoDB."""

from unittest.mock import patch

from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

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
    read = database.groups.find_one
    read.side_effect = [ServerSelectionTimeoutError("internal detail"), None]
    http = app.test_client()
    health = http.get("/api/health")
    assert health.status_code == 200
    client.return_value.start_session.assert_not_called()

    unavailable = http.get("/api/ready")
    assert unavailable.status_code == 503
    assert unavailable.get_json() == {"ready": False}
    assert unavailable.cache_control.no_store

    # An empty database is ready. Nobody has created a group yet.
    restored = http.get("/api/ready")
    assert restored.status_code == 200
    assert restored.get_json() == {"ready": True}
    assert restored.cache_control.no_store
    assert read.call_count == 2


@patch("api.app.MongoClient")
def test_standalone_server_is_not_ready(client):
    """A server that answers a ping but rejects snapshots cannot serve expenses."""
    app = create_app()
    database = client.return_value["runitback"]
    database.command.return_value = {"ok": 1.0}
    start = client.return_value.start_session
    snapshot = start.return_value.__enter__.return_value

    def find_one(*_args, session=None, **_kwargs):
        if session is snapshot and start.call_args.kwargs == {"snapshot": True}:
            raise OperationFailure("node needs to be a replica set member", 123)

    database.groups.find_one.side_effect = find_one
    response = app.test_client().get("/api/ready")
    assert response.status_code == 503
    assert response.get_json() == {"ready": False}
