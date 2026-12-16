"""RunItBack API."""

import os

from flask import Flask
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from api.accounts import accounts, require_session
from api.departures import create_departure_blueprint
from api.expense_routes import create_expense_blueprint
from api.expense_store import ExpenseWriteError
from api.group_access import group_access, require_member
from api.groups import create_group_blueprint
from api.ledger import expense_transaction
from api.repayment_routes import create_repayment_blueprint
from api.repayment_store import MongoRepaymentStore


def create_app(*, register_expenses=True):
    """Create the API and share one lazy MongoDB client per application."""
    app = Flask(__name__)
    client = MongoClient(
        os.getenv("MONGO_URI", "mongodb://127.0.0.1:27017"),
        connect=False,
        timeoutMS=1500,
    )
    database = client[os.getenv("MONGO_DBNAME", "runitback")]
    app.extensions["mongo"] = database

    app.register_blueprint(accounts)
    app.register_blueprint(create_group_blueprint(require_session))
    app.register_blueprint(create_departure_blueprint(require_session))
    app.register_blueprint(group_access)
    if register_expenses:
        app.register_blueprint(
            create_expense_blueprint(require_session, expense_transaction)
        )
    app.register_blueprint(
        create_repayment_blueprint(
            require_session, require_member, MongoRepaymentStore(database)
        )
    )

    @app.after_request
    def prevent_caching(response):
        response.cache_control.no_store = True
        return response

    @app.errorhandler(PyMongoError)
    def unavailable(_error):
        return {"error": "unavailable"}, 503

    @app.errorhandler(ExpenseWriteError)
    def expense_write_error(error):
        """Report conflicts and uncertain writes without database details."""
        return {"error": str(error)}, error.status

    @app.get("/api/health")
    def health():
        """Report that the API can serve requests."""
        return {"status": "ok"}

    @app.get("/api/ready")
    def ready():
        """Require the snapshot reads that expenses and Insights depend on.

        A standalone server answers a ping but rejects these, so a ping alone
        would report a database that cannot record expenses as ready.
        """
        try:
            with client.start_session(snapshot=True) as session:
                database.groups.find_one({}, {"_id": 1}, session=session)
        except PyMongoError:
            return {"ready": False}, 503, {"Cache-Control": "no-store"}
        return {"ready": True}, 200, {"Cache-Control": "no-store"}

    return app


if __name__ == "__main__":
    create_app().run(port=5002)
