# Vendor & Third-Party Risk Intelligence Platform

This platform ingests heterogeneous vendor profiles and risk records, extracts compliance, financial and operational
risk signals with **spaCy**, and scores vendors with a **transparent, deterministic weighted engine**. A **bounded
LLM** (Groq free tier) then explains the finished result. It never calculates or changes the score. Without an LLM
key, a deterministic template explanation is used instead.

> **Live demo:** Web: `https://<your-web-service>.onrender.com` · API docs: `https://<your-api-service>.onrender.com/docs`
> *(placeholders: fill in after deploying; see [Deploy](#deploy-for-free-render--mongodb-atlas-m0--groq))*

For the full design rationale, file atlas, scoring math and honest limitations, see
**[ENGINEERING_DEEP_DIVE.md](ENGINEERING_DEEP_DIVE.md)**.

## Architecture

```
 Browser ──► Next.js dashboard ──HTTPS/CORS──► FastAPI (Pydantic validation)
                                                   │
                         pipeline.run_vendor_analysis(vendor)
                                                   │
   risk records ──► spaCy lemma-lexicon extraction ──► deterministic weighted scoring ──► score · tier · mitigations
   (MongoDB)        nlp.py: category, keyword,          scoring.py: Σ weights of             (FINAL, stored with
                    exact sentence + char span           distinct categories → tier           scoring_snapshot)
                                                                                                    │ read-only copies
                                                                                                    ▼
                                                  llm.py: Groq qwen/qwen3.8-27b (sanitized, delimited evidence)
                                                          └─ on no key / 401 / 429 / timeout / error → deterministic template
                                                   │
                         MongoDB: vendors · risk_events · analysis_results (immutable audit history)
```

| Layer | Stack (verified versions) |
|---|---|
| API | Python 3.12 · FastAPI 0.162 · Pydantic 2.14 · Pandas 2.3 · httpx 0.28 |
| NLP | spaCy 3.8 + `en_core_web_sm` 3.8.0 (lemmatization, stop words, sentence segmentation) |
| Scoring | Pure-Python deterministic weighted engine, versioned (`SCORING_VERSION` 1.0.0) |
| LLM | Groq OpenAI-compatible REST, `qwen/qwen3.8-27b` (optional) → deterministic template fallback |
| Database | MongoDB 6 (Docker) locally, MongoDB Atlas M0 in production (pymongo 4.18) |
| Web | Next.js 16.4 (App Router) · React 19.3 · TypeScript · Tailwind CSS 4 |
| Hosting | Render free tier (two Docker web services) |

## Scoring model

Each **distinct** detected category adds its weight once:
`score = Σ weight[c]`, where weights are compliance 40, financial 30 and operational 20 (max 90).

| Tier | Score | | Detected → score |
|---|---|---|---|
| Low | 0 to < 20 | | none → 0 |
| Medium | 20 to < 50 | | operational → 20 · financial → 30 · compliance → 40 |
| High | 50 to < 80 | | fin+op → 50 · comp+op → 60 · comp+fin → 70 |
| Critical | 80 or more | | all three → 90 |

Mitigations are ordered by weight (highest risk first). Every analysis stores the exact weights, thresholds and
extractor version it used.

## Extraction quality (synthetic benchmark)

`eval/run_evaluation.py` runs the production extractor over **64 hand-labeled SYNTHETIC records** (17 source
types; 48 with risk, 16 clean controls incl. 11 hard negatives). Labels were fixed before the extractor was run.

| Category | Support | Precision | Recall | F1 |
|---|---|---|---|---|
| Compliance | 21 | 70.59% | 57.14% | 63.16% |
| Financial | 19 | 78.57% | 57.89% | 66.67% |
| Operational | 19 | 70.59% | 63.16% | 66.67% |
| **Micro-avg** | | **72.92%** | **59.32%** | **65.42%** |
| Macro-avg | | 73.25% | 59.40% | 65.50% |

Record-level exact match is 45.31%, and 11 of 16 clean controls raise a false alarm. The lexicon has no negation
handling ("no downtime") and misses paraphrases ("appears on the OFAC sanctions list"). This is a small, synthetic,
self-authored regression benchmark, not an independent accuracy estimate. Details and every error case are in
[ENGINEERING_DEEP_DIVE.md §6](ENGINEERING_DEEP_DIVE.md#6-verified-evaluation--test-results).

---

## Run locally

Requirements: Docker (Docker Desktop or OrbStack).

```bash
cp .env.example .env
```

Optional: set `GROQ_API_KEY=gsk_...` in `.env`. Without a key, analysis still runs fully and the Summary is built by
the deterministic template. The UI shows only "Summary" either way; the API's `explanation_source` field records
which produced it.

```bash
docker compose up --build
```

| Service | URL |
|---|---|
| Web dashboard | http://localhost:3000 |
| API + interactive docs | http://localhost:8000/docs |

To load 5 labeled demo vendors (marked "Sample data"; Low, Medium ×2, High and Critical):

```bash
docker compose exec backend python seed_demo.py
```

Or set `SEED_DEMO_DATA=true` in `.env` to seed automatically whenever the database starts empty.

### Tests and evaluation

The tests use a real MongoDB in an isolated `vendor_risk_test` database and never call the real Groq API.

```bash
docker compose exec backend pytest -v
```

```bash
docker compose exec backend python /eval/run_evaluation.py
```

```bash
docker compose exec backend pip-audit -r requirements.txt
```

```bash
cd frontend && npm ci && npm run lint && npm run build && npm audit
```

Latest results: **94 passed** · eval micro P/R/F1 **72.92% / 59.32% / 65.42%** · pip-audit and npm audit report
**0 known vulnerabilities**.

---

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness + DB connectivity |
| `POST / GET` | `/vendors` | Create / list vendors (with latest score and tier) |
| `GET / PUT / DELETE` | `/vendors/{id}` | Read / partial update / delete (cascades to records and analyses) |
| `POST / GET` | `/vendors/{id}/risk-events` | Ingest / list risk records |
| `POST` | `/vendors/{id}/analyze` | NLP → deterministic score → explanation; stored and returned |
| `GET` | `/vendors/{id}/analyses` | Immutable analysis history, newest first |
| `GET` | `/analytics/summary` | Pandas portfolio metrics over each vendor's latest analysis |
| `GET` | `/analytics/evaluation` | Precision/recall/F1 on the labeled synthetic benchmark (same code as the CLI) |
| `GET` | `/scoring/config` | Exact weights, thresholds, formula and scoring version |

### Sample: an auditable analysis

Real response from the seeded demo vendor *Helix Cloud Analytics*, with no Groq key configured (IDs and timestamp
elided):

```bash
curl -X POST http://localhost:8000/vendors/<vendor_id>/analyze
```

```json
{
  "score": 40.0,
  "risk_tier": "Medium",
  "mitigation_areas": ["Initiate legal & regulatory audit."],
  "detected_signals": [
    {
      "category": "compliance",
      "keyword_matched": "investigation",
      "context": "The data protection authority opened an investigation into how the vendor stores EU customer data.",
      "evidence_start": 0,
      "evidence_end": 98,
      "event_id": "<event_id>",
      "source": "Regulator notice"
    }
  ],
  "category_breakdown": { "compliance": 40.0 },
  "events_analyzed": 2,
  "scoring_snapshot": {
    "version": "1.0.0",
    "weights": { "compliance": 40.0, "financial": 30.0, "operational": 20.0 },
    "tier_thresholds": { "Critical": 80.0, "High": 50.0, "Medium": 20.0, "Low": 0.0 },
    "max_score": 90.0,
    "formula": "score = sum(weight[c] for c in distinct detected categories); tier = first tier (Critical, High, Medium, Low) whose threshold <= score"
  },
  "extractor_version": "spacy-lemma-lexicon/1.0 (core_web_sm 3.8.0)",
  "llm_explanation": "Helix Cloud Analytics scored 40/90, which places it in the Medium tier. Score drivers: Compliance (+40): 'investigation' in \"The data protection authority opened an investigation into how the vendor stores EU customer data.\". Priority actions: 1) Initiate legal & regulatory audit.",
  "explanation_source": "deterministic_template",
  "llm_status": "fallback_no_key",
  "llm_model": null,
  "llm_fallback_reason": "GROQ_API_KEY is not configured"
}
```

`category_breakdown` sums to `score`. Each signal points to `risk_events[event_id].event_text[evidence_start:evidence_end]`.
With a key, only `llm_explanation`, `explanation_source`, `llm_status` and `llm_model` change; every scored field
stays identical (tested).

---

## Security

- **Bounded LLM.** Groq receives only `vendor_name`, `score`, `risk_tier`, `mitigation_areas` and, for up to 12
  signals, (category, keyword, ≤300-char evidence sentence). It gets copies of the final result, and its text is
  never read back into any scored field.
- **Prompt-injection defense.** Untrusted text is NFKC-normalized, stripped of control, format and bidi characters,
  length-bounded and XML-escaped before being wrapped in `<untrusted_evidence>` tags, under a strict system prompt.
  The demo vendor *Bluepeak Logistics* includes an injection attempt; its score is unaffected.
- **Graceful degradation.** Missing or invalid key, 429, timeout, 5xx and malformed responses all return HTTP 200
  with the same deterministic result and a labeled template explanation.
- **Validation and errors.** Strict Pydantic models (length limits, unknown fields rejected, `profile_data` flat
  scalars only, keys cannot start with `$` or contain `.`). Malformed IDs return 400. DB failures return a generic
  503 and other errors a generic 500, never stack traces.
- **Configuration.** CORS is limited to `ALLOWED_ORIGINS`, secrets come only from env vars (`.env` is git-ignored),
  containers run as non-root, and the frontend sends security headers. Dependencies are pinned and audited.

---

## Deploy for free: Render + MongoDB Atlas M0 + Groq

1. **Repository.** `git init` at the root and push to GitHub. Never commit `.env` (it is git-ignored).
2. **MongoDB Atlas.** Create a free **M0** cluster and a database user with a generated password. Network Access:
   Render free instances have no static IP, so allow `0.0.0.0/0` (relying on TLS and the strong password) or Render's
   published outbound ranges if your dashboard lists them. Copy the SRV string as
   `mongodb+srv://USER:PASS@CLUSTER.mongodb.net/vendor_risk_db?retryWrites=true&w=majority`.
3. **Groq.** Create a free key at https://console.groq.com/keys.
4. **Render.** New → **Blueprint** → select the repo. `render.yaml` creates:
   - `vendor-risk-api`: `backend/Dockerfile` built from the repo root (so `eval/` ships with it), health check
     `/health`, `SEED_DEMO_DATA=true` (seeds labeled demo vendors only into an empty DB). When prompted, enter
     `MONGO_URI`, `GROQ_API_KEY` and `ALLOWED_ORIGINS=https://<web>.onrender.com`.
   - `vendor-risk-web`: `frontend/Dockerfile`. Enter `NEXT_PUBLIC_API_URL=https://<api>.onrender.com`. It is
     inlined at **build time** (Render passes env vars as Docker build args); after changing it, use **Clear build
     cache & deploy**.
5. **Verify.** `https://<api>.onrender.com/health` should return `"database":"connected"`, `/vendors` should list the
   5 demo vendors, and the web URL should load the dashboard. Then fill in the live-demo links at the top of this
   README.

**Free-tier notes:** services sleep after 15 minutes idle (the first request then takes about a minute), and each
has 512 MB RAM (enough for spaCy small + Pandas). Groq rate limits only switch the explanation to the template; the
score never changes.

---

## Resume-to-code traceability

| Claim | Implementation | Tests |
|---|---|---|
| **1. Heterogeneous ingestion:** processes heterogeneous vendor profiles and risk records to identify compliance, financial and operational signals | `backend/models.py` (`VendorCreate.profile_data`, `_validate_profile_data`, `RiskEventCreate`); `backend/main.py` (`create_vendor`, `update_vendor`, `create_risk_event`); `frontend/src/components/VendorForm.tsx` | `test_vendors.py` (incl. malformed/heterogeneous payloads), `test_risk_events.py` |
| **2. NLP + transparent weighted scoring** → tiers + prioritized mitigations | `backend/nlp.py` `extract_risk_signals`; `backend/scoring.py` `calculate_risk_score`, `RISK_WEIGHTS`, `TIER_THRESHOLDS`, `scoring_snapshot`; `backend/pipeline.py` `run_vendor_analysis`; `AnalysisView.tsx` | `test_nlp.py`, `test_scoring.py` (all 8 outcomes, hash-seed determinism), `test_analysis_pipeline.py` |
| **3. Precision/recall evaluation** of extraction effectiveness | `eval/labeled_vendor_records.json` (64 synthetic labeled records); `backend/evaluation.py` `evaluate_records`, `run_nlp_evaluation`; `eval/run_evaluation.py`; `GET /analytics/evaluation`; Pandas vendor-level analytics in `get_analytics_summary` | `test_evaluation.py` (independent recount, micro/macro consistency, CLI equals API), `test_analytics.py` |
| **4. Bounded LLM workflow**, scoring deterministic and auditable | `backend/llm.py` `build_llm_input`, `sanitize_untrusted_text`, `build_messages`, `generate_explanation`, `build_template_explanation`; `backend/pipeline.py` (read-only copies); `/analyses` history | `test_score_identical_with_and_without_groq_key`, `test_graceful_fallback` ×10, `test_llm_cannot_mutate_scored_values`, `test_llm_security.py` |
