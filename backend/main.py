"""Vendor & Third-Party Risk Intelligence API.

Analysis flow (POST /vendors/{id}/analyze):
  Vendor + Risk Events (MongoDB)
    -> spaCy NLP extraction          (nlp.extract_risk_signals)
    -> deterministic weighted score  (scoring.calculate_risk_score)
    -> score / tier / mitigations    (final, stored as-is)
    -> bounded Groq explanation      (llm.generate_explanation, read-only input)
"""
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List

import pandas as pd
from bson import ObjectId
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from database import (
    analysis_results_collection,
    client,
    ensure_indexes,
    risk_events_collection,
    vendors_collection,
)
from evaluation import run_nlp_evaluation
from models import (
    AnalysisResultResponse,
    RiskEventCreate,
    RiskEventResponse,
    VendorCreate,
    VendorResponse,
    VendorUpdate,
)
from pipeline import run_vendor_analysis
from scoring import RISK_WEIGHTS, TIER_THRESHOLDS, scoring_snapshot
from seed_demo import seed_demo_data

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("vendor_risk_api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        ensure_indexes()
    except PyMongoError:
        # The API still starts; requests that need the DB will return a clean 503.
        logger.warning("MongoDB unavailable at startup; indexes not ensured yet.")
    if os.getenv("SEED_DEMO_DATA", "").strip().lower() in ("1", "true", "yes"):
        try:
            created = seed_demo_data(only_if_empty=True)
            logger.info("Demo seed: %d vendor(s) created.", len(created))
        except PyMongoError:
            logger.warning("MongoDB unavailable at startup; demo data not seeded.")
    yield


app = FastAPI(title="Vendor Risk Intelligence API", version="1.0.0", lifespan=lifespan)


# ---- Safe error handling ----------------------------------------------------
@app.exception_handler(PyMongoError)
async def database_error_handler(_: Request, exc: PyMongoError):
    logger.error("Database error: %s", type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": "Database unavailable. Please try again shortly."})


@app.middleware("http")
async def catch_unhandled_exceptions(request: Request, call_next):
    """Never leak stack traces or internals; registered before CORS so error
    responses still carry CORS headers and the browser can read them."""
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})


def _allowed_origins() -> List[str]:
    raw = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


# ---- Helpers ----------------------------------------------------------------
def vendor_object_id(vendor_id: str = Path(..., max_length=64)) -> ObjectId:
    if not ObjectId.is_valid(vendor_id):
        raise HTTPException(status_code=400, detail="Invalid vendor ID")
    return ObjectId(vendor_id)


def get_vendor_or_404(oid: ObjectId) -> Dict[str, Any]:
    vendor = vendors_collection.find_one({"_id": oid})
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found")
    return vendor


def serialize_vendor(vendor: Dict[str, Any], latest: Dict[str, Any] | None = None) -> Dict[str, Any]:
    return {
        "id": str(vendor["_id"]),
        "name": vendor.get("name", ""),
        "industry": vendor.get("industry", ""),
        "geography": vendor.get("geography", ""),
        "profile_data": vendor.get("profile_data") or {},
        "created_at": vendor.get("created_at"),
        "is_demo": bool(vendor.get("is_demo", False)),
        "latest_analysis": (
            {
                "id": str(latest["_id"]),
                "score": latest["score"],
                "risk_tier": latest["risk_tier"],
                "analyzed_at": latest["analyzed_at"],
            }
            if latest
            else None
        ),
    }


def serialize_risk_event(event: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": str(event["_id"]),
        "vendor_id": event["vendor_id"],
        "source": event.get("source", ""),
        "event_text": event.get("event_text", ""),
        "category": event.get("category"),
        "date_reported": event.get("date_reported"),
    }


def serialize_analysis(result: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in result.items() if k != "_id"}
    out["id"] = str(result["_id"])
    return out


def latest_analyses_by_vendor(vendor_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    pipeline = [
        {"$match": {"vendor_id": {"$in": vendor_ids}}},
        {"$sort": {"analyzed_at": -1, "_id": -1}},
        {"$group": {"_id": "$vendor_id", "doc": {"$first": "$$ROOT"}}},
    ]
    return {row["_id"]: row["doc"] for row in analysis_results_collection.aggregate(pipeline)}


# ---- Health -----------------------------------------------------------------
@app.get("/health")
def health_check():
    try:
        client.admin.command("ping")
        db_status = "connected"
    except PyMongoError:
        db_status = "disconnected"
    return {"status": "ok", "database": db_status}


# ---- Vendor CRUD ------------------------------------------------------------
@app.post("/vendors", response_model=VendorResponse, status_code=status.HTTP_201_CREATED)
def create_vendor(vendor: VendorCreate):
    vendor_dict = vendor.model_dump()
    vendor_dict["created_at"] = datetime.now(timezone.utc)
    result = vendors_collection.insert_one(vendor_dict)
    vendor_dict["_id"] = result.inserted_id
    return serialize_vendor(vendor_dict)


@app.get("/vendors", response_model=List[VendorResponse])
def get_vendors(limit: int = Query(200, ge=1, le=1000)):
    vendors = list(vendors_collection.find().sort([("created_at", -1), ("_id", -1)]).limit(limit))
    latest = latest_analyses_by_vendor([str(v["_id"]) for v in vendors]) if vendors else {}
    return [serialize_vendor(v, latest.get(str(v["_id"]))) for v in vendors]


@app.get("/vendors/{vendor_id}", response_model=VendorResponse)
def get_vendor(oid: ObjectId = Depends(vendor_object_id)):
    vendor = get_vendor_or_404(oid)
    latest = latest_analyses_by_vendor([str(oid)]).get(str(oid))
    return serialize_vendor(vendor, latest)


@app.put("/vendors/{vendor_id}", response_model=VendorResponse)
def update_vendor(update_data: VendorUpdate, oid: ObjectId = Depends(vendor_object_id)):
    update_dict = update_data.model_dump(exclude_unset=True, exclude_none=True)
    if not update_dict:
        raise HTTPException(status_code=400, detail="No fields to update")

    result = vendors_collection.find_one_and_update(
        {"_id": oid}, {"$set": update_dict}, return_document=ReturnDocument.AFTER
    )
    if not result:
        raise HTTPException(status_code=404, detail="Vendor not found")
    latest = latest_analyses_by_vendor([str(oid)]).get(str(oid))
    return serialize_vendor(result, latest)


@app.delete("/vendors/{vendor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vendor(oid: ObjectId = Depends(vendor_object_id)):
    result = vendors_collection.delete_one({"_id": oid})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Vendor not found")
    # Cascade so analytics never count orphaned records.
    risk_events_collection.delete_many({"vendor_id": str(oid)})
    analysis_results_collection.delete_many({"vendor_id": str(oid)})
    return None


# ---- Risk-event ingestion ---------------------------------------------------
@app.post(
    "/vendors/{vendor_id}/risk-events",
    response_model=RiskEventResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_risk_event(event: RiskEventCreate, oid: ObjectId = Depends(vendor_object_id)):
    get_vendor_or_404(oid)
    event_dict = event.model_dump()
    event_dict["vendor_id"] = str(oid)
    event_dict["date_reported"] = datetime.now(timezone.utc)
    result = risk_events_collection.insert_one(event_dict)
    event_dict["_id"] = result.inserted_id
    return serialize_risk_event(event_dict)


@app.get("/vendors/{vendor_id}/risk-events", response_model=List[RiskEventResponse])
def get_vendor_risk_events(oid: ObjectId = Depends(vendor_object_id)):
    get_vendor_or_404(oid)
    events = risk_events_collection.find({"vendor_id": str(oid)}).sort([("date_reported", 1), ("_id", 1)])
    return [serialize_risk_event(e) for e in events]


# ---- Analysis ---------------------------------------------------------------
@app.post("/vendors/{vendor_id}/analyze", response_model=AnalysisResultResponse)
def analyze_vendor(oid: ObjectId = Depends(vendor_object_id)):
    vendor = get_vendor_or_404(oid)
    return serialize_analysis(run_vendor_analysis(vendor))


@app.get("/vendors/{vendor_id}/analyses", response_model=List[AnalysisResultResponse])
def get_vendor_analyses(
    oid: ObjectId = Depends(vendor_object_id),
    limit: int = Query(20, ge=1, le=100),
):
    get_vendor_or_404(oid)
    cursor = analysis_results_collection.find({"vendor_id": str(oid)}).sort([("analyzed_at", -1), ("_id", -1)]).limit(limit)
    return [serialize_analysis(r) for r in cursor]


# ---- Analytics --------------------------------------------------------------
@app.get("/analytics/summary")
def get_analytics_summary():
    """Portfolio metrics computed with Pandas over each vendor's latest analysis."""
    # Only analyses of vendors that still exist count toward portfolio metrics.
    vendor_ids = [str(v["_id"]) for v in vendors_collection.find({}, {"_id": 1})]
    results = list(
        analysis_results_collection.find(
            {"vendor_id": {"$in": vendor_ids}},
            {"vendor_id": 1, "score": 1, "risk_tier": 1, "detected_signals": 1, "analyzed_at": 1, "_id": 1},
        )
    )
    empty_tiers = {tier: 0 for tier in reversed(list(TIER_THRESHOLDS))}

    if not results:
        return {
            "total_analyzed": 0,
            "total_analyses": 0,
            "average_score": 0.0,
            "tier_distribution": empty_tiers,
            "signal_frequency": {cat: 0 for cat in RISK_WEIGHTS},
            "keyword_frequency": {},
        }

    # Load into Pandas DataFrame and keep only the latest analysis per vendor
    df = pd.DataFrame(results)
    df["_oid"] = df["_id"].astype(str)  # ObjectIds increase monotonically: stable tiebreaker
    df["score"] = pd.to_numeric(df.get("score"), errors="coerce").fillna(0.0)
    latest = df.sort_values(["analyzed_at", "_oid"]).drop_duplicates(subset="vendor_id", keep="last")

    tier_counts = latest["risk_tier"].value_counts() if "risk_tier" in latest else pd.Series(dtype=int)
    tier_distribution = {tier: int(tier_counts.get(tier, 0)) for tier in empty_tiers}

    # Flatten the list of signal dictionaries across all vendors
    signal_lists = latest["detected_signals"].tolist() if "detected_signals" in latest else []
    all_signals = [sig for sigs in signal_lists if isinstance(sigs, list) for sig in sigs if isinstance(sig, dict)]
    signal_frequency = {cat: 0 for cat in RISK_WEIGHTS}
    keyword_frequency: Dict[str, int] = {}
    if all_signals:
        sig_df = pd.DataFrame(all_signals)
        if "category" in sig_df:
            for cat, count in sig_df["category"].value_counts().items():
                signal_frequency[str(cat)] = int(count)
        if "keyword_matched" in sig_df:
            keyword_frequency = {
                str(k): int(v) for k, v in sig_df["keyword_matched"].dropna().value_counts().head(10).items()
            }

    return {
        "total_analyzed": int(len(latest)),
        "total_analyses": int(len(df)),
        "average_score": float(round(latest["score"].mean(), 2)),
        "tier_distribution": tier_distribution,
        "signal_frequency": signal_frequency,
        "keyword_frequency": keyword_frequency,
    }


@app.get("/analytics/evaluation")
def get_nlp_evaluation():
    # Returns the actual calculated metrics from the synthetic evaluation dataset
    return run_nlp_evaluation()


@app.get("/scoring/config")
def get_scoring_config():
    """Publishes the deterministic weights and thresholds so every score is auditable."""
    return scoring_snapshot()
