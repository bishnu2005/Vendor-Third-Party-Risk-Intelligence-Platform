"""MongoDB connection and collection handles.

Configuration comes only from environment variables:
  MONGO_URI      - full connection string (local Docker Mongo or MongoDB Atlas M0)
  MONGO_DB_NAME  - optional override of the database name (used by the test suite
                   so tests never touch application data)
"""
import os

from pymongo import ASCENDING, DESCENDING, MongoClient

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/vendor_risk_db")
DEFAULT_DB_NAME = "vendor_risk_db"

client = MongoClient(
    MONGO_URI,
    tz_aware=True,  # datetimes come back as UTC-aware, so the API emits explicit offsets
    serverSelectionTimeoutMS=int(os.getenv("MONGO_TIMEOUT_MS", "5000")),
    appname="vendor-risk-platform",
)

_db_name = os.getenv("MONGO_DB_NAME") or client.get_default_database(default=DEFAULT_DB_NAME).name
db = client[_db_name]

vendors_collection = db.vendors
risk_events_collection = db.risk_events
analysis_results_collection = db.analysis_results


def ensure_indexes() -> None:
    """Create the indexes the API's query patterns rely on. Idempotent."""
    risk_events_collection.create_index([("vendor_id", ASCENDING), ("date_reported", ASCENDING)])
    analysis_results_collection.create_index([("vendor_id", ASCENDING), ("analyzed_at", DESCENDING)])
