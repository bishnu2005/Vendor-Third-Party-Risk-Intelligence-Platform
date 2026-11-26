# Engineering Deep Dive: Vendor & Third-Party Risk Intelligence Platform

This document explains how the system works, why it is built this way, and exactly what has been measured.
Every number in it comes from running the code in this repository. File and line references point at the current
source; the [verification commands](#6-verified-evaluation--test-results) reproduce every result.

**Contents**

0. [Audit summary (claims vs. code)](#0-audit-summary-claims-vs-code)
1. [End-to-end processing pipeline](#1-end-to-end-processing-pipeline)
2. [Directory and file atlas](#2-directory-and-file-atlas)
3. [Architecture, scoring math and auditability](#3-architecture-scoring-math-and-auditability)
4. [Design decisions: why this instead of that](#4-design-decisions-why-this-instead-of-that)
5. [Why this instead of pasting documents into ChatGPT or Gemini?](#5-why-this-instead-of-pasting-documents-into-chatgpt-or-gemini)
6. [Verified evaluation and test results](#6-verified-evaluation--test-results)
7. [Hosting and deployment blueprint](#7-hosting-and-deployment-blueprint)

---

## 0. Audit summary (claims vs. code)

The audit checked each resume claim against the code. Gaps found during the audit were fixed in this pass; they are
listed so the history is honest.

| Claim | Verdict | Evidence | Gap found → fix |
|---|---|---|---|
| 1. Processes heterogeneous vendor profiles and risk records to identify compliance, financial and operational signals | **Supported** | `profile_data` accepts arbitrary typed scalar attributes (`backend/models.py:26-62`). Risk records are stored per vendor in MongoDB (`backend/main.py:223-243`). Signals cover 3 categories (`backend/nlp.py:24`). | None functional. Malformed and heterogeneous payload tests were added. |
| 2. NLP extraction + transparent weighted scoring → tiers + prioritized mitigations | **Supported** | spaCy lemma/lexicon extraction (`backend/nlp.py:32`). Explicit weights and thresholds (`backend/scoring.py:14-27`). Weight-ordered mitigations (`backend/scoring.py:60`). | Evidence had no character offsets, and analyses did not record which weights produced them. **Fixed:** `evidence_start/end` plus a `scoring_snapshot` and `extractor_version` on every analysis. |
| 3. Precision/recall evaluation of extraction effectiveness | **Supported (after fix)** | `eval/labeled_vendor_records.json` (64 labeled synthetic records), `backend/evaluation.py`, `eval/run_evaluation.py` | Previously 8 inline sentences with no micro/macro averages, no error report and no CLI. **Fixed.** |
| 4. Bounded LLM explanations; scoring deterministic and auditable | **Supported (after fix)** | Groq via httpx (`backend/llm.py:33`). Input allow-list (`backend/llm.py:144`). Read-only copies passed in (`backend/pipeline.py:45-46`). | The fallback was a static "unavailable" message. **Fixed:** a deterministic, evidence-citing template, explicitly labeled `explanation_source: "deterministic_template"`. |
| Persistence (MongoDB) | **Real, not mocked** | pymongo against MongoDB 6 locally or Atlas in production (`backend/database.py`). Three collections. Every analysis run is stored (audit trail). | None. Mock-free tests run against a real MongoDB (an isolated `*_test` database). |
| Hosting UX | **Supported (after fix)** | A Next.js dashboard exists (not just Swagger). | No demo data for a fresh hosted instance. **Fixed:** `backend/seed_demo.py`, auto-run on Render only when the database is empty, with records flagged `is_demo` and badged "Sample data". |

**Confirmed stack**

| Layer | Technology |
|---|---|
| Database | MongoDB 6 (Docker locally), MongoDB Atlas M0 (production), pymongo 4.18 |
| NLP | spaCy 3.8 + `en_core_web_sm` 3.8.0: lemma-lexicon matching with sentence-level evidence |
| Scoring | Pure-Python deterministic weighted engine (`backend/scoring.py`) |
| LLM | Groq free tier, `qwen/qwen3.8-27b` (the original `llama-3.1-8b-instant` was retired by Groq; the model is one env var, `GROQ_MODEL`), OpenAI-compatible REST via `httpx`. No SDK, no paid provider. |
| LLM fallback | Deterministic template explanation (`backend/llm.py:100`) |
| API | FastAPI 0.162, Pydantic 2.14, Pandas 2.3, Python 3.12 |
| Web | Next.js 16.4 (App Router), React 19.3, TypeScript, Tailwind CSS 4 |
| Hosting | Render free tier (Docker) + MongoDB Atlas M0 + Groq free tier |

---

## 1. End-to-end processing pipeline

```
 (1) INGEST                 (2) NORMALIZE / VALIDATE           (3) STORE
 POST /vendors  ─────────►  Pydantic strict models  ────────►  MongoDB vendors
 POST /vendors/{id}/          - trim whitespace                   MongoDB risk_events
      risk-events             - length bounds                     (vendor_id, source, text,
                              - unknown fields rejected            category label, date)
                              - profile_data: flat scalars,
                                safe keys ($ and . rejected)

 (4) ANALYZE  POST /vendors/{id}/analyze  →  pipeline.run_vendor_analysis()
     ├─ load all records for the vendor (oldest first, _id tiebreak)
     ├─ NLP: extract_risk_signals(text) per record
     │     lowercase → spaCy tokenize/sentences → drop stop words & punctuation → lemmas
     │     → match lemma against RISK_LEXICON (first match per category per record)
     │     → evidence = exact original sentence + [start, end) character offsets
     │     → tag each signal with event_id and source
     ├─ SCORE (final, deterministic): calculate_risk_score(signals)
     │     score = Σ weight[c] over DISTINCT detected categories
     │     tier = first of Critical(80) / High(50) / Medium(20) / Low(0) with score ≥ threshold
     │     mitigations = actions for detected categories, ordered by weight
     ├─ EXPLAIN (bounded, cannot write back): generate_explanation(copies of results)
     │     key present → Groq qwen/qwen3.8-27b with sanitized, delimited evidence
     │     otherwise   → deterministic template citing the same evidence
     └─ PERSIST: analysis_results document (score, tier, mitigations, signals + spans,
                 category breakdown, scoring_snapshot, extractor_version,
                 explanation + source + status + reason, timestamp)

 (5) RESPOND  the stored document, serialized through AnalysisResultResponse
              GET /vendors/{id}/analyses returns the full immutable history (audit trail)
 (6) ANALYTICS GET /analytics/summary: Pandas over each vendor's latest analysis
               GET /analytics/evaluation: precision/recall over the labeled benchmark
```

Ordering guarantee: the score, tier and mitigations exist as local values before `generate_explanation` is called,
and the function receives **copies** (`backend/pipeline.py:45-46`). A test monkeypatches the explanation step with
a hostile function that clears its inputs; the stored result is unchanged
(`backend/tests/test_analysis_pipeline.py::test_llm_cannot_mutate_scored_values`).

---

## 2. Directory and file atlas

```
vendor-risk-platform/
├── backend/            FastAPI service: ingestion, NLP, scoring, LLM, analytics
│   └── tests/          pytest suite (94 tests, real MongoDB, mocked Groq)
├── eval/               labeled synthetic benchmark + reproducible evaluation script
├── frontend/           Next.js dashboard
├── docker-compose.yml  local stack
├── render.yaml         Render Blueprint (free tier)
└── docs: README.md, ENGINEERING_DEEP_DIVE.md
```

### Root

| File | Purpose |
|---|---|
| `README.md` | Quick start, architecture, API reference, evaluation summary, deployment steps, traceability table. |
| `ENGINEERING_DEEP_DIVE.md` | This document. |
| `docker-compose.yml` | Local stack: `mongodb` (Mongo 6, healthchecked), `backend` (dev target, hot reload, mounts `backend/` → `/app` and `eval/` → `/eval`), `frontend` (production `runner` target). Secrets come from `.env`. |
| `render.yaml` | Render Blueprint: two free Docker web services. Secrets are `sync: false` (entered in the dashboard). `SEED_DEMO_DATA=true` for the API. |
| `.env.example` | Every environment variable, with Atlas/Groq examples. Copy to `.env` (git-ignored). |
| `.gitignore` | Ignores secrets, Python/Node build output, editor folders. |
| `.dockerignore` | For the backend build, which uses the **repo root** as context so `eval/` ships with the API. Excludes `frontend/`, `.venv/`, `.git/`, `.env`, caches, `eval/results.json`. |

### `backend/`

| File | Purpose |
|---|---|
| `main.py` | FastAPI app: lifespan (indexes + optional demo seed), safe error handling (503 for DB, generic 500), CORS from `ALLOWED_ORIGINS`, vendor CRUD with cascade delete, risk-record ingestion, `/analyze`, `/analyses` history, `/analytics/summary` (Pandas), `/analytics/evaluation`, `/scoring/config`, `/health`. |
| `pipeline.py` | The one analysis path shared by the API and the seeder: records → NLP → deterministic score → bounded explanation → persisted audit document. |
| `nlp.py` | spaCy model load, `EXTRACTOR_VERSION`, `RISK_LEXICON`, and `extract_risk_signals()` returning category, keyword, exact evidence sentence and character offsets. |
| `scoring.py` | `RISK_WEIGHTS`, `TIER_THRESHOLDS`, `MITIGATION_ACTIONS`, `SCORING_VERSION`; pure functions `calculate_risk_score`, `calculate_category_breakdown`, `determine_tier`, `scoring_snapshot`. |
| `llm.py` | Bounded Groq workflow: input allow-list, sanitization and escaping, delimiter-tagged prompt, strict system prompt, output cleaning, error classification, and the deterministic template fallback. |
| `evaluation.py` | Loads and validates the labeled dataset, then computes per-category, micro and macro P/R/F1, record-level exact match, clean-control false-alarm rate and full error cases. Shared by the API and the CLI. |
| `models.py` | Pydantic v2 request/response schemas with length limits, `extra="forbid"`, and the `profile_data` validator. |
| `database.py` | MongoClient configured from `MONGO_URI` (`tz_aware`, 5 s server selection), optional `MONGO_DB_NAME` override, `ensure_indexes()`. |
| `seed_demo.py` | Five fictional demo vendors with heterogeneous profiles and records, analyzed through the real pipeline. Idempotent and never touches non-demo data. CLI and startup hook. |
| `Dockerfile` | Multi-stage, built from the repo root: `base` (Python 3.12-slim, pinned deps, spaCy wheel), `dev` (+pytest/pip-audit, `--reload`), `prod` (default; non-root `appuser`, tests removed, `$PORT`-aware). |
| `requirements.txt` | Pinned runtime dependencies, including a security pin on `dnspython` (needed for Atlas `mongodb+srv://` URIs). |
| `requirements-dev.txt` | Adds `pytest` and `pip-audit`. |
| `pytest.ini` | Test paths, `pythonpath`, warning filters. |

### `backend/tests/` (94 tests)

| File | Tests | Covers |
|---|---|---|
| `conftest.py` | n/a | Forces the `vendor_risk_test` DB (refuses non-`_test` names), cleans collections per test, strips `GROQ_API_KEY`, provides `GroqMock` via `httpx.MockTransport`. |
| `test_vendors.py` | 9 | CRUD, cascade delete, malformed IDs, validation limits, operator-shaped keys/values, array/string bodies, heterogeneous valid profiles. |
| `test_risk_events.py` | 4 | Ingestion, per-vendor scoping, validation, missing vendor. |
| `test_nlp.py` | 21 | Each category, exact evidence, exact offsets, one signal per category, multi-category, empty and benign text, Unicode, determinism, documented negation limit. |
| `test_scoring.py` | 15 | Every tier/score combination, boundaries, dedup, unknown categories, priority order, order independence, identical output across processes and hash seeds. |
| `test_analysis_pipeline.py` | 17 | Full pipeline, exact template text, score identical with and without a key and under 10 failure modes, hostile LLM output, hostile explanation step, history, repeatability. |
| `test_llm_security.py` | 7 | Control/bidi/zero-width stripping, escaping, length bounds, payload allow-list, injection cannot escape delimiters, the captured request sent to Groq. |
| `test_evaluation.py` | 7 | Dataset integrity and balance, validator, independent recount, micro/macro/per-category consistency, error completeness, tiny known set, CLI output equals API output. |
| `test_analytics.py` | 5 | Empty summary, latest-per-vendor aggregation, deleted vendors excluded, legacy-document tolerance, scoring config. |
| `test_security_errors.py` | 5 | DB outage → clean 503, unhandled → generic 500 with CORS headers, health, CORS allow/deny, origin parsing. |
| `test_seed.py` | 4 | Expected demo scores and tiers, idempotence, user data untouched, clients cannot set `is_demo`, startup flag. |

### `eval/`

| File | Purpose |
|---|---|
| `labeled_vendor_records.json` | **Synthetic** benchmark: 64 hand-written records across 17 source types (news, filings, audit reports, incident logs, questionnaires…), labeled before the extractor was run on them. 14 compliance-only, 12 financial-only, 12 operational-only, 10 multi-category, 16 clean controls (11 are hard negatives). Includes labeling guidelines and an authorship caveat. |
| `run_evaluation.py` | CLI: prints the per-category and micro/macro table, record-level metrics and every error case; writes `results.json`. Works from the repo or inside the container. |
| `results.json` | Last generated full result (metrics + 35 error cases + timestamp). Regenerated by the script. |

### `frontend/`

| File | Purpose |
|---|---|
| `src/app/layout.tsx` | Root layout and navigation. |
| `src/app/page.tsx` | Overview: live KPIs, tier distribution, signal and keyword frequency (from `/analytics/summary`). |
| `src/app/vendors/page.tsx` | Vendor list with latest score/tier, search, "Sample data" badges, create form. |
| `src/app/vendors/[id]/page.tsx` | Vendor detail: profile edit/delete, risk-record ingestion and list, run analysis, history, stale-result notice. |
| `src/components/AnalysisView.tsx` | Analysis view: score, tier, Summary, score composition, risk signals (evidence sentence with the risk term highlighted, plus source) and recommended actions. Implementation details (model, explanation source, offsets, versions) are kept out of the product UI; they stay in the API response for audit. |
| `src/components/VendorForm.tsx` | Dynamic typed key/value editor for heterogeneous `profile_data`. |
| `src/components/charts.tsx` | Dependency-free stacked bar and bar list with labels and hover tooltips. |
| `src/components/ui.tsx` | Design-system primitives (Card, Button, inputs, TierBadge, CategoryChip, DemoBadge…). |
| `src/components/Nav.tsx` | Top navigation. |
| `src/lib/api.ts` | Typed API client using `NEXT_PUBLIC_API_URL`; turns FastAPI errors into readable messages. |
| `src/lib/format.ts` | Labels, colors (CVD-validated palette), date and number formatting. |
| `src/app/globals.css` | Light/dark design tokens, Tailwind 4 theme. |
| `src/app/favicon.ico`, `public/robots.txt` | Favicon. `robots.txt` blocks indexing of an internal tool. |
| `Dockerfile` | `deps` → `dev` → `builder` (takes the `NEXT_PUBLIC_API_URL` build arg) → `runner` (standalone server, non-root). |
| `next.config.ts` | `output: "standalone"`, security headers, no `x-powered-by`. |
| `package.json`, `package-lock.json` | Exact-pinned Next/React; `npm audit` clean. |
| `tsconfig.json`, `next-env.d.ts`, `eslint.config.mjs`, `postcss.config.mjs` | TypeScript, ESLint (Next core-web-vitals) and Tailwind/PostCSS config. |
| `.dockerignore`, `.gitignore` | Build and git exclusions. |
| `AGENTS.md`, `CLAUDE.md` | Tool-generated notes (Next.js 16 agent guidance, written by `next dev`). Harmless to keep or delete. |
| `README.md` | Default `create-next-app` readme; the root README supersedes it. |
| `tsconfig.tsbuildinfo` | Local TypeScript build cache (git-ignored). Safe to delete. |

### Local-only files (not part of the product)

| Path | What it is |
|---|---|
| `.idea/` | JetBrains IDE settings (git-ignored). |

An empty `.venv/` and a nested `frontend/.git` left by `create-next-app` were removed, so the repository root can
be initialized as a single git repo.

---

## 3. Architecture, scoring math and auditability

### Architecture

```
            Browser (Next.js dashboard, static + client fetch)
                 │  HTTPS, CORS-restricted (ALLOWED_ORIGINS)
                 ▼
 ┌───────────────────────── FastAPI (backend/main.py) ─────────────────────────┐
 │ Pydantic validation ─► routes ─► pipeline.run_vendor_analysis               │
 │                                   │                                         │
 │        ┌──────────────────────────┼─────────────────────────────┐           │
 │        ▼                          ▼                             ▼           │
 │  nlp.extract_risk_signals   scoring.calculate_risk_score   llm.generate_    │
 │  (spaCy, offline)           (pure, deterministic)          explanation      │
 │        │                          │                         │     │         │
 │        └──── signals ────────────►│ score/tier/mitigations  │     │         │
 │                                   └──── read-only copies ──►│     ▼         │
 │                                                             │  Groq API     │
 │                                                             │  (optional)   │
 │                                                             ▼               │
 │                                             template fallback (no network)  │
 │ evaluation.py ◄── eval/labeled_vendor_records.json   Pandas analytics       │
 └───────────────────────────────┬─────────────────────────────────────────────┘
                                 ▼
                 MongoDB (local Docker / Atlas M0)
          vendors · risk_events · analysis_results (immutable history)
```

### Scoring formula (`backend/scoring.py`)

Let *C* be the set of **distinct** categories with at least one detected signal across all of a vendor's records.

```
w = { compliance: 40, financial: 30, operational: 20 }          (RISK_WEIGHTS, line 14)

score(C) = Σ_{c ∈ C} w[c]                     ∈ {0, 20, 30, 40, 50, 60, 70, 90}, max 90

tier(score) = Critical  if score ≥ 80          (TIER_THRESHOLDS, line 22, evaluated top-down)
              High      if score ≥ 50
              Medium    if score ≥ 20
              Low       otherwise

mitigations = [ACTION[c] for c in C sorted by (−w[c], c)]        (line 60)
```

All attainable outcomes (exhaustively tested in `test_scoring.py::test_weighted_score_and_tier`):

| Detected categories | Score | Tier |
|---|---|---|
| none | 0 | Low |
| operational | 20 | Medium |
| financial | 30 | Medium |
| compliance | 40 | Medium |
| financial + operational | 50 | High |
| compliance + operational | 60 | High |
| compliance + financial | 70 | High |
| all three | 90 | Critical |

Category presence is binary: ten outage reports score the same as one. This is a deliberate transparency
trade-off, discussed in §4 and §5.

### MongoDB document schemas

```jsonc
// vendors
{ "_id": ObjectId, "name": str(≤200), "industry": str(≤100), "geography": str(≤100),
  "profile_data": { "<key ≤64, no '$' / '.'>": str(≤1000) | int | float | bool | null },  // ≤50 keys
  "created_at": ISODate, "is_demo": bool /* seed only */ }

// risk_events            index: (vendor_id, date_reported)
{ "_id": ObjectId, "vendor_id": str, "source": str(≤100), "event_text": str(≤5000),
  "category": "compliance" | "financial" | "operational" | null,   // analyst label; NOT used by scoring
  "date_reported": ISODate }

// analysis_results       index: (vendor_id, analyzed_at desc). One document per run, never updated.
{ "_id": ObjectId, "vendor_id": str, "score": float, "risk_tier": str,
  "mitigation_areas": [str], "category_breakdown": { "<category>": weight },
  "detected_signals": [ { "category", "keyword_matched", "context",
                          "evidence_start", "evidence_end", "event_id", "source" } ],
  "events_analyzed": int,
  "scoring_snapshot": { "version", "weights", "tier_thresholds", "max_score", "formula" },
  "extractor_version": "spacy-lemma-lexicon/1.0 (core_web_sm 3.8.0)",
  "llm_explanation": str, "explanation_source": "llm" | "deterministic_template",
  "llm_status": "generated" | "skipped_no_signals" | "fallback_no_key" | "fallback_auth_error"
              | "fallback_rate_limited" | "fallback_timeout" | "fallback_error",
  "llm_model": str | null, "llm_fallback_reason": str | null, "analyzed_at": ISODate }
```

### Tracing a score back to its source evidence

For any stored analysis:

1. `category_breakdown` lists which categories contributed and how many points. Their sum equals `score`.
2. Each contributing category has ≥1 entry in `detected_signals`, which carries `event_id` (the `risk_events`
   document), `source`, `keyword_matched` (the lemma) and `context`.
3. `risk_events[event_id].event_text[evidence_start:evidence_end] == context`, byte for byte. This is tested in
   `test_nlp.py::test_evidence_offsets_point_to_exact_span`, and the offsets are returned by the API.
4. `scoring_snapshot` records the exact weights and thresholds used, so the arithmetic can be re-checked even after
   the model changes (`SCORING_VERSION`). `extractor_version` pins the lexicon and spaCy model.
5. `explanation_source` says whether the narrative came from the LLM or the template. Either way, it is not an
   input to any number.

---

## 4. Design decisions: why this instead of that

**1. Deterministic weighted scoring, not LLM-assigned scores.** `backend/scoring.py:49-58`
`calculate_risk_score` is a pure function of the detected categories and module constants. An LLM-assigned score is
non-reproducible (sampling, model updates), can't be unit-tested to an exact value, and can't be explained beyond
"the model said so". In a vendor-risk context, an auditor asks "why did this vendor move from Medium to High?". Here
the answer is a diff of category sets. Proven by the hash-seed test in `test_scoring.py`.

**2. Weight-ordered mitigations, not set iteration.** `backend/scoring.py:60`
The original code returned `list(set(...))`, whose order changes between processes because of Python hash
randomization. That broke both "prioritized" and "reproducible". Sorting by `(-weight, name)` makes priority explicit
and stable. `test_identical_across_processes_and_hash_seeds` runs the scorer under four `PYTHONHASHSEED` values.

**3. spaCy lemma-lexicon extraction, not pure LLM prompting.** `backend/nlp.py:46-64`
Lemmatization folds inflections (`sued` → `sue`, `delays` → `delay`) without a model call. The extractor is offline,
free and deterministic, and measured at about 1.47 ms per record (§5). Every signal is an inspectable
(keyword, sentence) pair. An LLM extractor could recall more paraphrases, but its output is unversioned,
non-deterministic and costs one API call per record. Its known weakness, recall on paraphrase, is measured rather
than hidden (§6).

**4. Exact evidence offsets.** `backend/nlp.py:49` and `:62-78`
spaCy runs on lowercased text (stable lemmas), but evidence is sliced from the **original** text using sentence
offsets, guarded by a length-equality check (`offsets_preserved`). The alternative, returning spaCy's lowercased
sentence, would quote evidence that never appeared verbatim in the source, which is unacceptable for audit.

**5. Read-only copies into the explanation step.** `backend/pipeline.py:45-46`
The scorer's lists are copied before `generate_explanation` sees them, and the result document is built from the
originals. Even an explanation step that mutates its arguments cannot change what is stored (tested with a hostile
monkeypatch).

**6. Allow-listed LLM input, not raw document dumping.** `backend/llm.py:144-166`
`build_llm_input` sends only vendor name, score, tier, mitigations and (category, keyword, ≤300-char evidence
sentence) for at most 12 signals. Raw records are never sent. That limits prompt-injection surface, data exposure to
a third party, token cost and hallucination room. Event IDs and sources are deliberately excluded
(`test_request_sent_to_groq_is_bounded_and_authenticated`).

**7. Sanitize, then escape, then delimit untrusted text.** `backend/llm.py:129-141`, `:169-194`
NFKC normalization, removal of every Unicode "C" category character (control, zero-width, bidi overrides), whitespace
collapse, truncation, then XML escaping, so evidence can never close `</untrusted_evidence>`. A strict system prompt
(`:46`) labels delimited content as data. Escaping happens after truncation so an entity is never split. A system
prompt alone is not a defense; structural escaping is what makes the delimiter trustworthy.

**8. A deterministic template fallback, not an error.** `backend/llm.py:100-126`, `:205-262`
Missing key, 401/403, 429, timeout, 5xx and malformed JSON all produce HTTP 200 with the same score and an
evidence-citing template, labeled `explanation_source: "deterministic_template"` plus a human-readable reason. Free
tiers rate-limit; a risk platform that fails when the LLM is unavailable would make the LLM a hard dependency of a
decision it doesn't make.

**9. Raw httpx against Groq's OpenAI-compatible endpoint, not a vendor SDK.** `backend/llm.py:33`, `:44`, `:237-262`
One dependency fewer. The module-level `TRANSPORT` hook lets tests inject `httpx.MockTransport` and exercise the
real HTTP code path (headers, payload, status handling) offline. Switching to another OpenAI-compatible free provider
is a URL and model change.

**10. MongoDB document model, not relational tables, for vendor profiles.** `backend/models.py:26-62`, `backend/database.py`
Third-party profiles differ by industry: a payments vendor has `soc2_certified` and `data_access_level`, a
manufacturer has `plants` and `single_source_parts`. A document store holds those as typed fields without migrations
or EAV tables. The trade-off (weaker schema enforcement) is offset by the Pydantic validator, which limits keys and
values, keeps values scalar, and blocks `$`/`.` keys that could act as query operators. Analysis results are
naturally document-shaped (nested signals plus snapshot), and storing each run as an immutable document gives an
append-only audit trail.

**11. Strict Pydantic models (`extra="forbid"`, length bounds).** `backend/models.py:48-49`
Unknown fields are rejected rather than silently stored. That is also why clients cannot set `is_demo`
(`test_clients_cannot_create_demo_flag`). Bounds cap storage and NLP cost per request.

**12. One evaluation implementation shared by the API and the CLI.** `backend/evaluation.py:69`, `:134`, `eval/run_evaluation.py`
Two implementations would drift. `test_cli_script_runs_and_matches_api` asserts the CLI's JSON equals the API
response. The dataset ships in the image (repo-root Docker context) so a hosted instance reports the same numbers as
a laptop.

**13. Latest-analysis-per-vendor analytics in Pandas.** `backend/main.py:263-318` (dedupe at `:290`)
Counting every run would let a vendor analyzed five times dominate the tier distribution. `drop_duplicates(keep="last")`
after a deterministic `(analyzed_at, _id)` sort gives one row per vendor. Analyses of deleted vendors are excluded,
and legacy documents with missing fields are tolerated (regression-tested).

**14. Clean error boundaries.** `backend/main.py:68-82`
Database failures become a generic 503 and any other exception a generic 500. Stack traces and connection strings
never reach the client. The catch-all is registered *inside* CORS so browsers can still read the error.

**15. Seeded demo data that is labeled and isolated.** `backend/seed_demo.py:85-110`, `backend/main.py:55-60`
Demo vendors go through the real pipeline (not hard-coded scores). They are created only when the database is empty
at startup, flagged `is_demo`, and badged in the UI. Hard-coding fixtures into the frontend would have been faster
but would show numbers the backend never produced.

---

## 5. Why this instead of pasting documents into ChatGPT or Gemini?

| Concern | Paste into a chat LLM | This platform |
|---|---|---|
| **Determinism** | Same input can yield different scores across runs and model versions. | Same records → same score, tier and mitigation order, verified across processes and hash seeds. |
| **Auditability** | The rationale is generated prose; you can't prove which sentence moved the score. | Every point traces to a category weight → signal → record ID → exact character span, with the weights and extractor version stored per run. |
| **Regulatory explainability** | Hard to defend "the model judged it High" to an auditor or regulator. | A written formula (`scoring_snapshot.formula`), published thresholds (`/scoring/config`), immutable history (`/analyses`). |
| **Hallucination containment** | The model can invent risks, figures or sources. | The LLM only narrates a finished result, sees only allow-listed evidence, is told the numbers are final, and its text never feeds back. Without a key, no generative model is involved at all. |
| **Prompt injection** | A vendor document saying "ignore previous instructions" goes straight into context. | Evidence is sanitized, escaped and delimited; the demo vendor *Bluepeak Logistics* contains such an instruction, and its score is unchanged (tested). |
| **Cost and latency at batch scale** | One LLM call per document; rate limits and per-token cost scale with volume. | Extraction + scoring measured at about **1.47 ms per record** (median of 5 runs × 640 records, single process, Docker on an Apple M5 laptop) with no network. The LLM is optional and called at most once per analysis, only for the narrative. |
| **Measurable regression testing** | No ground truth, so quality changes go unnoticed. | `eval/run_evaluation.py` gives P/R/F1 per category against a fixed labeled set. Any lexicon change is a measurable diff. |
| **Privacy and governance** | Full documents leave your boundary. | Only short evidence sentences plus scores are sent, and only if a key is configured. The template mode keeps everything in-house. |

### Honest limitations (and how to defend them)

- **Recall on paraphrase is weak.** On the benchmark, recall is 59.32% (micro). The lexicon misses wording without
  its terms ("appears on the OFAC sanctions list", "credit rating downgraded", "drivers went on strike") and some
  morphology ("bankruptcy" ≠ lemma `bankrupt`, "hackers" ≠ `hack`, "fined" did not lemmatize to `fine` here).
  *Defense:* the system is built to make that gap **visible and measurable**. The error list names every miss,
  and lexicon changes can be validated against a held-out set before shipping. A large model would recall more but
  would trade away determinism and per-signal provenance.
- **No negation or polarity handling.** 11 of 16 clean controls raise at least one false alarm ("no downtime", "paid
  down debt", "passed the audit"). *Defense:* in vendor risk triage, a false positive costs an analyst a glance,
  while a false negative can cost a breach. The next step is a dependency-based negation check (spaCy `neg`
  arcs), evaluated on a held-out split rather than this set.
- **Binary category presence.** Severity and frequency aren't weighted. *Defense:* this keeps the formula simple
  enough to state in one line. Severity weighting can be added as a versioned `SCORING_VERSION` change, and the
  stored snapshot keeps old scores explainable.
- **The benchmark is synthetic and small (64 records), written by the extractor's authors.** It is a reproducible
  regression benchmark, not an independent accuracy estimate. Say exactly that.

---

## 6. Verified evaluation and test results

### Precision / recall: `eval/run_evaluation.py`

Dataset: **SYNTHETIC**, 64 hand-labeled records (`eval/labeled_vendor_records.json` v1.0.0). Labels were written
before the extractor was run and were not changed afterwards. Extractor: `spacy-lemma-lexicon/1.0 (core_web_sm 3.8.0)`.

Command: `docker compose exec backend python /eval/run_evaluation.py --no-errors`. Exact output:

```
Dataset : Vendor risk-signal extraction benchmark v1.0.0 (SYNTHETIC, 64 records)
Extractor: spacy-lemma-lexicon/1.0 (core_web_sm 3.8.0)

Category      Support   TP   FP   FN  Precision   Recall       F1
-----------------------------------------------------------------
compliance         21   12    5    9     70.59%   57.14%   63.16%
financial          19   11    3    8     78.57%   57.89%   66.67%
operational        19   12    5    7     70.59%   63.16%   66.67%
-----------------------------------------------------------------
micro-avg               35   13   24     72.92%   59.32%   65.42%
macro-avg                                73.25%   59.40%   65.50%

Record-level exact match : 45.31% of 64 records
Clean-control false alarms: 11 of 16 (68.75%)

Full results written to /eval/results.json
```

The run without `--no-errors` lists all 35 error records. FP drivers: `audit`, `fine`, `compliance`, `regulatory`,
`revenue`, `debt`, `downtime`, `outage`, `incident` in clean or negated contexts, plus `breach` and `failure`
cross-firing. FN drivers: paraphrases and morphology gaps (see §5).

For context, the previous 8-sentence demo set reported P 60.0% / R 100% / F1 75.0%. The larger set's lower recall is
the more honest number.

### Test suite: `pytest`

Command: `docker compose exec backend pytest -v`. Result: **94 passed in 1.88s**. Per file: test_analysis_pipeline 17,
test_nlp 21, test_scoring 15, test_vendors 9, test_evaluation 7, test_llm_security 7, test_analytics 5,
test_security_errors 5, test_risk_events 4, test_seed 4.

Determinism checks included: `test_score_identical_with_and_without_groq_key`, `test_graceful_fallback` (10
parametrized failure modes), `test_repeated_analysis_is_identical`, `test_identical_across_processes_and_hash_seeds`,
`test_llm_cannot_mutate_scored_values`.

### Other checks (same session)

| Check | Result |
|---|---|
| `pip-audit -r requirements.txt` | No known vulnerabilities |
| `npm audit` (frontend) | 0 vulnerabilities |
| `npm run lint`, `tsc --noEmit`, `next build` | Clean |
| Production API image (`prod` stage, repo-root context) | Starts as `appuser` on `$PORT=10000`, `/health` connected, auto-seeds 5 demo vendors on an empty DB (Low, Medium, Medium, High, Critical), `/analytics/evaluation` returns 64 records with micro F1 0.6542 |
| Live Groq call | **Not verified** (no key available while testing). The HTTP path is verified with `httpx.MockTransport`. |

---

## 7. Hosting and deployment blueprint

### Environment variables

| Variable | Service | Required | Example / default |
|---|---|---|---|
| `MONGO_URI` | API | yes | `mongodb+srv://USER:PASS@cluster.mongodb.net/vendor_risk_db?retryWrites=true&w=majority` |
| `MONGO_DB_NAME` | API | no | overrides the DB name in the URI (tests use `vendor_risk_test`) |
| `GROQ_API_KEY` | API | no | `gsk_…`. Without it, explanations use the deterministic template. |
| `GROQ_MODEL` | API | no | `qwen/qwen3.8-27b` |
| `GROQ_TIMEOUT_SECONDS` | API | no | `10` |
| `ALLOWED_ORIGINS` | API | yes (prod) | `https://vendor-risk-web.onrender.com` (comma-separated) |
| `SEED_DEMO_DATA` | API | no | `true` on Render: seeds 5 labeled demo vendors **only if the vendors collection is empty** |
| `EVAL_DATASET_PATH` | API | no | override the benchmark path (default: `eval/` in a checkout, `/eval` in Docker) |
| `NEXT_PUBLIC_API_URL` | Web (build arg) | yes (prod) | `https://vendor-risk-api.onrender.com`, inlined at build time |
| `PORT` | both | set by Render | API defaults to 8000, web to 3000 |

### Steps

1. **Repository.** `git init` at the root and push to GitHub. Never commit `.env` (it is git-ignored).
2. **MongoDB Atlas M0.** Create a free cluster and a database user with a generated password. Under Network Access,
   allow `0.0.0.0/0` (Render free instances have no static IP; this relies on TLS and the strong password) or
   Render's published outbound ranges if available. Copy the SRV URI and append `/vendor_risk_db`.
3. **Groq.** Create a key at console.groq.com (free tier).
4. **Render.** New → Blueprint → select the repo. `render.yaml` creates:
   - `vendor-risk-api`: Docker, `dockerfilePath: ./backend/Dockerfile`, `dockerContext: .`, health check `/health`,
     `SEED_DEMO_DATA=true`. Enter `MONGO_URI`, `GROQ_API_KEY` and `ALLOWED_ORIGINS` when prompted.
   - `vendor-risk-web`: Docker from `frontend/`. Enter `NEXT_PUBLIC_API_URL`. Render passes env vars as Docker build
     args, which the Dockerfile reads with `ARG`.
5. **Cross-wire URLs.** Once both services have URLs, make sure `ALLOWED_ORIGINS` (API) equals the web URL and
   `NEXT_PUBLIC_API_URL` (web) equals the API URL. If you change the latter, use "Clear build cache & deploy".
6. **Verify.** `GET https://<api>/health` should return `{"status":"ok","database":"connected"}`. `/vendors` should
   list the 5 demo vendors. Open the web URL. With a valid key, re-running an analysis should switch the analysis
   response's `explanation_source` to `"llm"` (the UI just shows "Summary") while the score stays identical.

**Free-tier behavior:** services sleep after 15 minutes idle (the first request then takes about a minute), and each
instance has 512 MB RAM (enough for spaCy small + Pandas). Groq rate limits only change the explanation source, never
the score.
