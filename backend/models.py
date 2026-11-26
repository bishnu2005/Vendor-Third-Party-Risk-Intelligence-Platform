"""Pydantic request/response schemas with strict input bounds.

Every client-supplied string has an explicit length limit, and `profile_data`
(the heterogeneous vendor attributes) is restricted to flat scalar values with
safe keys, so nothing a client sends can become a MongoDB operator or an
unbounded document.
"""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---- Limits (shared with tests) ---------------------------------------------
MAX_NAME_LEN = 200
MAX_SHORT_FIELD_LEN = 100
MAX_PROFILE_FIELDS = 50
MAX_PROFILE_KEY_LEN = 64
MAX_PROFILE_VALUE_LEN = 1000
MAX_SOURCE_LEN = 100
MAX_EVENT_TEXT_LEN = 5000

RiskCategory = Literal["compliance", "financial", "operational"]
ProfileValue = Union[str, int, float, bool, None]


def _validate_profile_data(value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if value is None:
        return value
    if len(value) > MAX_PROFILE_FIELDS:
        raise ValueError(f"profile_data may contain at most {MAX_PROFILE_FIELDS} fields")
    cleaned: Dict[str, Any] = {}
    for raw_key, item in value.items():
        key = raw_key.strip()
        if not key:
            raise ValueError("profile_data keys must not be empty")
        if len(key) > MAX_PROFILE_KEY_LEN:
            raise ValueError(f"profile_data keys must be at most {MAX_PROFILE_KEY_LEN} characters")
        if key.startswith("$") or "." in key or "\x00" in key:
            raise ValueError("profile_data keys must not start with '$' or contain '.' or null bytes")
        if isinstance(item, str):
            item = item.strip()
            if len(item) > MAX_PROFILE_VALUE_LEN:
                raise ValueError(f"profile_data values must be at most {MAX_PROFILE_VALUE_LEN} characters")
        cleaned[key] = item
    return cleaned


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- Vendor Models -----------------------------------------------------------
class VendorBase(_StrictModel):
    name: str = Field(min_length=1, max_length=MAX_NAME_LEN)
    industry: str = Field(min_length=1, max_length=MAX_SHORT_FIELD_LEN)
    geography: str = Field(min_length=1, max_length=MAX_SHORT_FIELD_LEN)
    profile_data: Dict[str, ProfileValue] = Field(default_factory=dict)

    @field_validator("profile_data")
    @classmethod
    def _check_profile(cls, value):
        return _validate_profile_data(value)


class VendorCreate(VendorBase):
    pass


class VendorUpdate(_StrictModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=MAX_NAME_LEN)
    industry: Optional[str] = Field(default=None, min_length=1, max_length=MAX_SHORT_FIELD_LEN)
    geography: Optional[str] = Field(default=None, min_length=1, max_length=MAX_SHORT_FIELD_LEN)
    profile_data: Optional[Dict[str, ProfileValue]] = None

    @field_validator("profile_data")
    @classmethod
    def _check_profile(cls, value):
        return _validate_profile_data(value)


class LatestAnalysisSummary(BaseModel):
    id: str
    score: float
    risk_tier: str
    analyzed_at: datetime


class VendorResponse(BaseModel):
    id: str
    name: str
    industry: str
    geography: str
    profile_data: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    is_demo: bool = False  # True only for records created by seed_demo.py
    latest_analysis: Optional[LatestAnalysisSummary] = None


# --- Risk Event Models -------------------------------------------------------
class RiskEventCreate(_StrictModel):
    source: str = Field(min_length=1, max_length=MAX_SOURCE_LEN)
    event_text: str = Field(min_length=1, max_length=MAX_EVENT_TEXT_LEN)
    category: Optional[RiskCategory] = None


class RiskEventResponse(BaseModel):
    id: str
    vendor_id: str
    source: str
    event_text: str
    category: Optional[str] = None
    date_reported: datetime


# --- Analysis Models ---------------------------------------------------------
class DetectedSignal(BaseModel):
    category: str
    keyword_matched: str = ""
    context: str = ""
    evidence_start: Optional[int] = None  # character offsets of `context` in the source record
    evidence_end: Optional[int] = None
    event_id: Optional[str] = None
    source: Optional[str] = None


class ScoringSnapshot(BaseModel):
    version: str
    weights: Dict[str, float]
    tier_thresholds: Dict[str, float]
    max_score: float
    formula: str


class AnalysisResultResponse(BaseModel):
    id: str
    vendor_id: str
    score: float
    risk_tier: str
    mitigation_areas: List[str] = Field(default_factory=list)
    detected_signals: List[DetectedSignal] = Field(default_factory=list)
    category_breakdown: Dict[str, float] = Field(default_factory=dict)
    events_analyzed: int = 0
    scoring_snapshot: Optional[ScoringSnapshot] = None
    extractor_version: Optional[str] = None
    llm_explanation: Optional[str] = None
    explanation_source: Optional[str] = None  # "llm" | "deterministic_template"
    llm_status: Optional[str] = None
    llm_model: Optional[str] = None
    llm_fallback_reason: Optional[str] = None
    analyzed_at: datetime
