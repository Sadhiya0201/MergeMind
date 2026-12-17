# MergeMind Implementation Plan & Technical Audit

> **Scope & Accuracy Note:** This document reflects the exact state of the MergeMind repository as inspected on disk. Existing source files were not modified. Implemented behavior is distinguished explicitly from missing capabilities and proposed hackathon tasks.

---

## 1. Repository Snapshot & Actual Architecture

MergeMind is currently a **Python 3.13 backend prototype** (`README.md:22, 56`) with no web server, frontend UI, or GitHub PR webhook integration (`README.md:56-58`). It combines **Groq** (`openai/gpt-oss-120b`) for diff analysis with **Hindsight Cloud** (`hindsight-client`) for persistent team memory (`README.md:5, 22-27`; `requirements.txt:1-4`).

### Directory Layout

| Path | Role | Notes |
| --- | --- | --- |
| `README.md` (`1-66`) | Project overview, setup, test commands, and known limitations | Documents prototype scope |
| `requirements.txt` (`1-4`) | Pinned dependencies | `hindsight-client==1.3.2`, `groq==1.7.0`, `python-dotenv==1.2.4`, `pytest==9.2.0` |
| `.gitignore` (`1-5`) | Ignored paths | `.env`, `.venv/`, `__pycache__/`, `node_modules/`, `.github/modernize/` |
| `backend/__init__.py`, `backend/app/__init__.py`, `backend/app/memory/__init__.py`, `backend/tests/__init__.py` | Empty package markers | Note: `backend/app/review/__init__.py` does not exist (imported as a namespace package) |
| `backend/app/memory/hindsight_store.py` (`1-100`) | Hindsight persistence wrapper (`HindsightMemory`) | Bank initialization, `retain`, `recall`, `reflect`, `close` |
| `backend/app/review/review_engine.py` (`1-225`) | AI review & evidence validation (`MergeMindReviewEngine`) | `review_diff`, `verify_evidence`, `close` |
| `backend/app/review/feedback_engine.py` (`1-75`) | Developer feedback ingestion (`MergeMindFeedback`) | `record_feedback`, `close` |
| `backend/tests/test_evidence.py` (`1-81`) | Offline `pytest` unit suite | 4 tests for `verify_evidence` |
| `backend/tests/test_review_engine.py` (`1-45`) | Live manual integration script | Exercises `MergeMindReviewEngine.review_diff` |
| `backend/tests/test_memory.py` (`1-44`) | Live manual integration script | Exercises `HindsightMemory.initialize`, `remember`, `recall` |
| `backend/tests/test_feedback.py` (`1-43`) | Live manual integration script | Stores synthetic accepted & rejected feedback |
| `backend/tests/test_feedback_recall.py` (`1-31`) | Live manual integration script | Recalls stored synthetic feedback |
| `backend/tests/test_groq.py` (`1-42`) | Live manual integration script | Checks raw Groq API connectivity |
| `backend/tests/inspect_memory.py` (`1-22`) | Diagnostic script | Prints `vars(result)` and `vars(item)` from `recall()` |
| `poc/smoke_test.py` (`1-79`) | Standalone Hindsight SDK PoC | Uses `mergemind-smoke-test` bank (`create_bank`, `retain`, `recall`, `reflect`) |
| `MergeMind/` | Untracked nested directory (`git status`) | Contains only `.git/` and `.venv/` (no source files) |

### Runtime Data Flow (As Implemented)

```text
Code diff + filename + context
   │
   ▼
MergeMindReviewEngine.review_diff()        [backend/app/review/review_engine.py:89-217]
   │  1. Validate non-empty diff           [:97-98]
   │  2. Build recall query (filename + context) [:100-103]
   ▼
HindsightMemory.recall()                   [backend/app/memory/hindsight_store.py:68-80]
   │  Calls client.recall(..., max_tokens=2048, budget="mid")
   ▼
MergeMindReviewEngine.review_diff()        [backend/app/review/review_engine.py:107-193]
   │  3. Normalize recalled items (id, text, type, document_id, tags, context) [:109-121]
   │  4. Inject JSON memories + diff into Groq prompt (model="openai/gpt-oss-120b") [:123-193]
   │  5. Parse & validate JSON object + findings list [:195-213]
   ▼
MergeMindReviewEngine.verify_evidence()    [backend/app/review/review_engine.py:29-87, 215]
   │  6. Verify cited evidence_ids exist in current recall batch;
   │     downgrade invalid/ungrounded team_precedent -> general_best_practice
   ▼
Structured review dict returned to caller

--- Separate / Manual Feedback Path ---
Caller supplies finding metadata + decision ("accepted" | "rejected") + explanation
   │
   ▼
MergeMindFeedback.record_feedback()        [backend/app/review/feedback_engine.py:14-71]
   │  Validates fields, builds narrative + tags, calls remember()
   ▼
HindsightMemory.remember()                 [backend/app/memory/hindsight_store.py:51-66]
      Calls client.retain(...)
```

---

## 2. Implemented Features

1. **Hindsight Team Memory Client (`HindsightMemory`)** — `backend/app/memory/hindsight_store.py:12-100`
   - Loads `.env` via `load_dotenv()` (`line 9`) and validates `HINDSIGHT_BASE_URL` and `HINDSIGHT_API_KEY` (`lines 16-23`).
   - Configurable `HINDSIGHT_BANK_ID` defaulting to `"mergemind-team"` (`lines 25-28`), with `timeout=60.0` (`line 33`).
   - Supports bank initialization (`initialize`, `lines 36-49`), retention (`remember`, `lines 51-66`), recall (`recall`, `lines 68-80`), reflection (`reflect`, `lines 82-95`), and connection teardown (`close`, `lines 97-100`).

2. **AI Diff Review Engine (`MergeMindReviewEngine`)** — `backend/app/review/review_engine.py:14-225`
   - Validates `GROQ_API_KEY` (`lines 18-21`), initializes `Groq` and `HindsightMemory`, and calls `self.memory.initialize()` on startup (`lines 23-25`).
   - Hardcodes `self.model = "openai/gpt-oss-120b"` (`line 27`) and requests structured JSON output via `response_format={"type": "json_object"}` with `max_completion_tokens=1500` (`lines 185-193`).
   - Guards against blank diffs (`lines 97-98`), empty Groq responses (`lines 197-198`), malformed JSON (`lines 200-205`), non-dict responses (`lines 207-208`), and missing/non-list `findings` (`lines 210-213`).
   - Closes both `self.llm` and `self.memory` in `close()` (`lines 219-225`).

3. **Prompt-Level Grounding & Precedent Distinction** — `backend/app/review/review_engine.py:129-169`
   - Enforces a 10-rule system prompt instructing the model to never invent historical decisions or `evidence_ids`, to use `team_precedent` only when supplied memory directly supports the finding, to fall back to `general_best_practice` with `evidence_ids: []` when evidence is missing/indirect/irrelevant, and to respect the context/scope of rejected feedback (`lines 135-149`).

4. **Deterministic Evidence ID Verification (`verify_evidence`)** — `backend/app/review/review_engine.py:29-87`
   - Cross-checks every finding's `evidence_ids` against the `id`s retrieved in the current `recall()` call and populates `historical_evidence` with the exact recalled memory text (`lines 41-85`).

5. **Developer Feedback Ingestion (`MergeMindFeedback`)** — `backend/app/review/feedback_engine.py:5-75`
   - Restricts `decision` to `{"accepted", "rejected"}` (`lines 8, 26-31`) and validates non-empty string inputs (`lines 33-43`).
   - Formats structured feedback narrative, context, and tags before persisting to Hindsight (`lines 45-71`).

---

## 3. Hindsight Memory Workflow

### Configuration & Bank Initialization
- `HindsightMemory.__init__` (`backend/app/memory/hindsight_store.py:15-34`) instantiates `Hindsight(base_url=..., api_key=..., timeout=60.0)` and binds `self.bank_id` from `HINDSIGHT_BANK_ID` (default `"mergemind-team"`).
- `HindsightMemory.initialize` (`lines 36-49`) calls `self.client.create_bank(...)` with `name="MergeMind Team Memory"` and a mission statement instructing Hindsight to retain historical review decisions, accepted/rejected suggestions, conventions, and reasons, while distinguishing confirmed preferences from isolated decisions.

### Retention (`remember`)
- `HindsightMemory.remember` (`backend/app/memory/hindsight_store.py:51-66`) calls:
  ```python
  self.client.retain(
      bank_id=self.bank_id,
      content=content,
      context=context,
      document_id=document_id,
      tags=tags,
  )
  ```
- Used by `MergeMindFeedback.record_feedback` (`backend/app/review/feedback_engine.py:66-71`) and tested directly in `backend/tests/test_memory.py:13-22` and `poc/smoke_test.py:47-52, 60-66`.

### Retrieval (`recall`)
- `HindsightMemory.recall` (`backend/app/memory/hindsight_store.py:68-80`) calls `self.client.recall(bank_id=self.bank_id, query=query, max_tokens=max_tokens, budget="mid")` with default `max_tokens=2048`.
- In `MergeMindReviewEngine.review_diff` (`backend/app/review/review_engine.py:100-121`), the query is:
  ```python
  f"Relevant team conventions and previous review decisions for changes in {filename}. Review context: {context}"
  ```
- Each item in `getattr(recalled, "results", [])` is included only if both `item.id` and `item.text` are `str`, preserving `id`, `text`, `type`, `document_id`, `tags`, and `context` (`lines 109-121`).

### Reflection (`reflect`)
- `HindsightMemory.reflect` (`backend/app/memory/hindsight_store.py:82-95`) calls `self.client.reflect(bank_id=self.bank_id, query=query, budget=budget)` (default `budget="low"`) and returns `result.text`.
- **Current status:** Exercised only in `poc/smoke_test.py:71-77` via raw `client.reflect`; **not** called anywhere in `MergeMindReviewEngine`, `MergeMindFeedback`, or `backend/tests/`.

---

## 4. Code Review and Feedback Workflow

### Code Review Execution
1. Caller instantiates `MergeMindReviewEngine()` (`backend/app/review/review_engine.py:17-27`), initializing Groq and ensuring the Hindsight bank exists.
2. Caller invokes `engine.review_diff(diff, filename="unknown", context="")` (`lines 89-94`).
3. Engine retrieves team memories from Hindsight (`lines 100-121`) and serializes them as formatted JSON—or `"No relevant historical team decisions were found."` if empty (`lines 123-127`).
4. Engine sends `system_prompt` (`lines 129-169`) and `user_prompt` (`lines 171-183`) containing `FILENAME`, `ADDITIONAL CONTEXT`, `RETRIEVED TEAM MEMORIES`, and `CODE DIFF` to Groq (`lines 185-193`).
5. Engine parses JSON, validates `review` is a `dict` with a `list` under `"findings"`, runs `self.verify_evidence(findings, memories)`, and returns `review` (`lines 200-217`).

### Feedback Capture (Currently Decoupled)
- There is **no automated link** between `review_diff()` output and `MergeMindFeedback.record_feedback()`.
- Instead, feedback is recorded manually by instantiating `MergeMindFeedback()` (`backend/app/review/feedback_engine.py:10-12`) and calling `record_feedback(...)` (`lines 14-71`) with:
  - `finding_title`, `finding_problem`, `recommendation`
  - `decision` (`"accepted"` or `"rejected"`, normalized via `.strip().lower()`)
  - `explanation`, `document_id`, `filename="unknown"`
- `record_feedback` constructs:
  - `content` (`lines 45-52`) summarizing the finding, problem, recommendation, `ACCEPTED`/`REJECTED` decision, developer explanation, and file.
  - `context` (`lines 54-58`) noting decision and file.
  - `tags` (`lines 60-64`): `["developer-feedback", f"decision-{decision}", "code-review"]`.
- Demonstrated manually in `backend/tests/test_feedback.py:10-37` (`billing.py` accepted Decimal suggestion; `services/sync.py` rejected redundant `try/except` suggestion).

---

## 5. Evidence-Backed Findings

`MergeMindReviewEngine.verify_evidence` (`backend/app/review/review_engine.py:29-87`) enforces structural provenance on the `findings` list returned by Groq:

1. **Lookup index (`lines 41-45`):** Maps `memory["id"] -> memory` for recalled items that have a truthy `id`.
2. **Non-dict guard (`lines 50-51`):** Skips any non-dictionary entry in `findings`.
3. **General best practice normalization (`lines 53-58`):** If `finding.get("basis") != "team_precedent"`, forces:
   - `basis = "general_best_practice"`
   - `evidence_ids = []`
   - `historical_evidence = []`
4. **ID deduplication & membership filtering (`lines 60-72`):** For `team_precedent` findings, ensures `evidence_ids` is a list and filters via `dict.fromkeys(...)` to unique strings present in `memory_by_id`.
5. **Fallback on ungrounded citations (`lines 74-77`):** If `valid_ids` is empty (e.g., all IDs were hallucinated), downgrades `basis` to `"general_best_practice"` and clears `evidence_ids` and `historical_evidence`.
6. **Evidence hydration (`lines 78-83`):** When `valid_ids` is non-empty, sets `evidence_ids = valid_ids` and populates `historical_evidence` with `[memory_by_id[eid]["text"] for eid in valid_ids]`.

**Explicitly Documented Boundary (`backend/app/review/review_engine.py:38`, `README.md:59`):**
- `verify_evidence` checks **evidence identity** (did this ID come from the current Hindsight recall response?), **not semantic support** or decision polarity (`accepted` vs. `rejected`).

---

## 6. Memory-On vs. Memory-Off Demo

### Current State
- **Not implemented.** `README.md:60` explicitly notes: *"A controlled before-and-after benchmark of learning from newly retained feedback remains future work."*
- `MergeMindReviewEngine.__init__` (`backend/app/review/review_engine.py:24-25`) unconditionally creates a `HindsightMemory` instance and calls `initialize()`, and `review_diff()` (`line 105`) unconditionally queries `self.memory.recall()`. There is no flag or mode to run a Memory-Off baseline through the same engine.

### Existing Building Blocks for the Demo
The repository already contains two concrete domain scenarios across existing test/PoC files that can power a crisp Memory-On vs. Memory-Off comparison once a `use_memory` toggle is added:
1. **Monetary Precision (`billing.py`)** — `backend/tests/test_review_engine.py:8-27`, `backend/tests/test_feedback.py:11-19`, `poc/smoke_test.py:38-39`:
   - Diff uses `float(amount) + float(tax)` and bare `except:`.
   - **Memory-Off:** Flags general issues as `general_best_practice` (`evidence_ids: []`).
   - **Memory-On:** Recalls the team's accepted `Decimal` decision and emits `basis: "team_precedent"` with verified `evidence_ids` and `historical_evidence`.
2. **Scoped Exception Propagation (`services/sync.py`)** — `backend/tests/test_feedback.py:24-35`, `backend/tests/test_feedback_recall.py:12`, `poc/smoke_test.py:60-68`:
   - Team previously **rejected** wrapping every service call in `try/except` in `services/sync.py` because a global error handler handles those exceptions.
   - **Memory-Off:** Generic AI reviewer is likely to suggest adding local `try/except` blocks.
   - **Memory-On:** Recalls the rejected suggestion and suppresses redundant `try/except` advice in `services/sync.py` (rule 6, `backend/app/review/review_engine.py:144-145`).

---

## 7. Missing Features

Based on `README.md:54-60` and inspection of `backend/`:

1. **Memory-On vs. Memory-Off toggle & evaluation script** — No `use_memory` parameter on `MergeMindReviewEngine` or `review_diff()`, and no benchmark/demo runner comparing baseline vs. memory-augmented reviews (`review_engine.py:17-27, 89-127`; `README.md:60`).
2. **Web API & Frontend UI** — No HTTP server (e.g., FastAPI) and no UI for submitting diffs, inspecting evidence-backed findings, or clicking Accept/Reject (`README.md:56-57`).
3. **GitHub Pull Request Integration** — No webhook listener, GitHub API diff fetching, or automated PR review comment posting (`README.md:58`).
4. **Closed-Loop Review-to-Feedback Plumbing** — `review_diff` findings do not generate stable `finding_id`/`document_id` handles or route directly into `MergeMindFeedback.record_feedback`.
5. **Runtime Use of `HindsightMemory.reflect()`** — `reflect()` (`hindsight_store.py:82-95`) is implemented in the store wrapper but unused by `MergeMindReviewEngine` or any convention summary endpoint.
6. **Semantic / Polarity Verification on Cited Evidence** — `verify_evidence()` (`review_engine.py:29-87`) does not verify semantic entailment or check whether a cited memory's tag/context indicates `decision-rejected` vs. `decision-accepted`.
7. **Mocked Unit Tests for Review, Memory, and Feedback** — Only `verify_evidence` has offline unit tests (`backend/tests/test_evidence.py:1-81`).
8. **Multi-Repo / Bank Isolation Strategy** — `HINDSIGHT_BANK_ID` is a single env-level setting defaulting to `"mergemind-team"` (`hindsight_store.py:25-28`).

---

## 8. Tests (Inventory & Observed Results)

| File | Type | Scope | Observed Status |
| --- | --- | --- | --- |
| `backend/tests/test_evidence.py` (`1-81`) | Offline `pytest` unit tests (4 cases) | `verify_evidence`: valid ID, fabricated ID rejection, mixed IDs, `general_best_practice` normalization | **Ran in this session** (`.\.venv\Scripts\python.exe -m pytest backend\tests\test_evidence.py -v`): **4 passed in 2.26s** |
| `backend/tests/test_groq.py` (`1-42`) | Live standalone script | Groq `openai/gpt-oss-120b` completion | Not executed in this session (requires live Groq API) |
| `backend/tests/test_memory.py` (`1-44`) | Live standalone script | `HindsightMemory.initialize`, `remember` (`SYNTHETIC-mergemind-memory-check-001`), `recall` | Not executed in this session (requires live Hindsight Cloud) |
| `backend/tests/test_feedback.py` (`1-43`) | Live standalone script | `MergeMindFeedback.record_feedback` for accepted (`billing.py`) & rejected (`services/sync.py`) cases | Not executed in this session |
| `backend/tests/test_feedback_recall.py` (`1-31`) | Live standalone script | `HindsightMemory.recall` on the 2 feedback scenarios | Not executed in this session |
| `backend/tests/test_review_engine.py` (`1-45`) | Live standalone script | `MergeMindReviewEngine.review_diff` on synthetic `billing.py` diff | Not executed in this session |
| `backend/tests/inspect_memory.py` (`1-22`) | Diagnostic script | Inspects raw attributes of `HindsightMemory.recall()` result & items | Not executed in this session |
| `poc/smoke_test.py` (`1-79`) | Live standalone PoC | Raw `Hindsight` SDK (`mergemind-smoke-test` bank): `create_bank`, `retain`, `recall`, `reflect` | Not executed in this session |

---

## 9. Risks & Technical Debt

1. **Pytest Collection Executes Live API Scripts (High):**
   `test_groq.py` (`15-42`), `test_memory.py` (`5-44`), `test_feedback.py` (`5-43`), `test_feedback_recall.py` (`5-31`), and `test_review_engine.py` (`5-45`) live under `backend/tests/` and execute network calls at **module import time** (no `if __name__ == "__main__":` guard and no `test_*` functions). Running bare `pytest` without targeting `test_evidence.py` triggers live Groq/Hindsight API calls and mutates the configured Hindsight bank.
2. **Default Bank Pollution (`mergemind-team`) (High):**
   `HindsightMemory.__init__` (`hindsight_store.py:25-28`) defaults to `"mergemind-team"`, and live test scripts write `SYNTHETIC-*` records (`test_memory.py:19`, `test_feedback.py:17, 33`) into whatever bank `.env` points to. Synthetic data can contaminate live demos unless separate bank IDs are enforced.
3. **Recall Query Blind to Diff Content (Medium-High):**
   `review_diff()` queries Hindsight using only `filename` and `context` (`review_engine.py:100-103`), omitting the diff itself. When `context=""`, cross-file or pattern-specific conventions (e.g., `float` arithmetic, bare `except`, SQL string interpolation) may not be retrieved unless the filename happens to match past memories.
4. **Evidence Polarity & Semantic Gap (Medium):**
   `verify_evidence()` (`review_engine.py:29-87`) returns only `text` strings in `historical_evidence` (`lines 80-83`) and does not surface `tags` or `decision` polarity (`decision-accepted` vs. `decision-rejected`), nor verify that the cited text actually supports the finding.
5. **Unvalidated Finding Schema & Output Truncation (Medium):**
   `review_diff()` validates `isinstance(review, dict)` and `isinstance(findings, list)` (`review_engine.py:207-213`), but does not check `review["summary"]` (assumed present in `test_review_engine.py:30`) or per-finding keys (`severity`, `title`, `problem`, `recommendation`). Large diffs could also hit `max_completion_tokens=1500` (`line 192`) and raise `json.JSONDecodeError`.
6. **Startup & Per-Call Latency / No Graceful Degradation (Medium):**
   `MergeMindReviewEngine.__init__` performs a blocking `create_bank` call (`review_engine.py:25`) every time an engine instance is created, and `review_diff` has no fallback if Hindsight `recall()` times out (`timeout=60.0` at `hindsight_store.py:33`).
7. **Repository Hygiene (Low):**
   - Untracked nested `MergeMind/` directory containing `.git/` and `.venv/` at the repo root.
   - Missing `backend/app/review/__init__.py`.

---

## 10. Prioritized Hackathon Tasks

### P0 — Demo-Critical & Reliability Foundations

1. **Add `use_memory` Switch + Memory-On vs. Memory-Off Demo Runner**
   - **Targets:** `backend/app/review/review_engine.py`, new `poc/demo_before_after.py` (or `scripts/demo_comparison.py`).
   - **Work:** Add `use_memory: bool = True` to `review_diff()` (or `MergeMindReviewEngine`) so Memory-Off skips `HindsightMemory.recall()` and sets `memories = []` while sharing the exact same prompt/model/schema. Return metadata (`memory_enabled`, `recalled_count`, `recalled_memories`) alongside `summary` and `findings`. Build a scripted two-scenario demo (`billing.py` and `services/sync.py`) showing: (a) baseline Memory-Off review -> (b) feedback retention -> (c) Memory-On review citing `team_precedent` and suppressing rejected advice.
2. **Fix Pytest Hygiene & Add Offline Mocked Tests**
   - **Targets:** `backend/tests/test_*.py`, `backend/tests/test_evidence.py`.
   - **Work:** Move or guard live scripts (`test_groq.py`, `test_memory.py`, `test_feedback.py`, `test_feedback_recall.py`, `test_review_engine.py`, `inspect_memory.py`) under `scripts/` or `if __name__ == "__main__":` so `pytest` runs cleanly offline. Add mocked unit tests for `MergeMindReviewEngine.review_diff`, `MergeMindFeedback.record_feedback` validation, and `HindsightMemory` env/error handling. Use an isolated `HINDSIGHT_BANK_ID` for integration tests.
3. **Improve Recall Query & Output Schema Validation**
   - **Targets:** `backend/app/review/review_engine.py:100-105, 195-217`.
   - **Work:** Include a concise excerpt/summary of added/modified diff lines in the Hindsight recall query (`lines 100-103`). Validate `summary` (defaulting safely if missing) and required finding keys (`severity`, `title`, `problem`, `recommendation`) before `verify_evidence()`.

### P1 — Interactive End-to-End Product Loop

4. **Expose FastAPI Backend Endpoints**
   - **Targets:** New `backend/app/api/main.py` (plus `fastapi`, `uvicorn` in `requirements.txt`).
   - **Work:** Create endpoints wrapping existing classes:
     - `POST /api/review` -> `MergeMindReviewEngine.review_diff` (with `use_memory` toggle)
     - `POST /api/feedback` -> `MergeMindFeedback.record_feedback`
     - `GET /api/memories/reflect` -> `HindsightMemory.reflect`
     - `GET /api/memories/recall` -> `HindsightMemory.recall`
5. **Build Lightweight Demo UI (Side-by-Side Comparison + One-Click Feedback)**
   - **Targets:** New `frontend/` (or minimal single-page UI served by FastAPI).
   - **Work:** Paste diff / select preset sample (`billing.py`, `services/sync.py`), toggle **Memory-Off vs. Memory-On**, render `team_precedent` badges with expandable `historical_evidence` + `evidence_ids`, and provide **Accept / Reject + Explanation** controls calling `POST /api/feedback` with auto-generated `document_id`.
6. **Enrich Evidence Payload with Provenance Metadata**
   - **Targets:** `backend/app/review/review_engine.py:78-85`.
   - **Work:** In `verify_evidence()`, attach structured `evidence_details` (`id`, `document_id`, `tags`, `context`, `text`) in addition to `historical_evidence` strings so the UI/caller can distinguish `decision-accepted` from `decision-rejected` memories.

### P2 — Stretch Goals & Polish

7. **GitHub PR Integration**
   - Fetch real PR diffs via GitHub API/CLI (`gh pr diff`) and post structured findings with evidence citations as PR comments; ingest PR review replies as feedback.
8. **Team Conventions Summary View (`reflect`) & Per-Repo Bank Scoping**
   - Surface `HindsightMemory.reflect()` (`hindsight_store.py:82-95`) in a "Team Memory" view and support repo-scoped `bank_id` naming.
9. **Repo Cleanup**
   - Remove the unused nested `MergeMind/` directory and add `backend/app/review/__init__.py`.
