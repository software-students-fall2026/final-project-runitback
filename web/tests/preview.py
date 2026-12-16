"""Disposable local accounts. Excluded from the web container."""

import secrets

from web.app import create_app
from web.tests.accounts import MemoryAccounts

DEMO_IDS = {"member": "demo-member", "outsider": "demo-outsider"}


def preview_app():
    """Give each browser a separate session against the same local accounts."""
    accounts = MemoryAccounts(fixture_ids=DEMO_IDS)
    for name in DEMO_IDS:
        accounts.register(name, f"Local-{name}-only!")
    app = create_app(accounts, secret_key=secrets.token_hex(32))
    app.config.update(
        SESSION_COOKIE_SECURE=False,
        SESSION_COOKIE_NAME="rib_local_preview",
        SERVER_NAME="127.0.0.1:5180",
        TRUSTED_HOSTS=["127.0.0.1"],
    )
    return app


if __name__ == "__main__":
    preview_app().run(host="127.0.0.1", port=5180, debug=False, use_reloader=False)
