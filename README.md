# MergeMind

**Every review teaches. Every merge gets smarter.**

MergeMind is a workspace-aware AI code-review application. It combines Groq-based code analysis with Hindsight persistent memory so a review can use relevant decisions and conventions recorded by developers in earlier reviews.

A developer submits a code diff, MergeMind recalls relevant workspace memories, asks Groq to analyse the change, validates any memory evidence cited by the model, and saves the review in PostgreSQL. When a developer accepts or rejects a finding and explains the decision, MergeMind saves the structured feedback in PostgreSQL and attempts to retain the experience in that workspace's Hindsight bank for future reviews.

## Project links

- **Live application:** https://mergemind-k8n2.onrender.com
- **Source repository:** https://github.com/Sadhiya0201/MergeMind

> The deployed URL and the source branch should be checked together before a judging session to ensure the public deployment contains the same version described here.

## Why MergeMind

Code-review tools often repeat generic suggestions because they do not know a team's historical decisions. MergeMind gives each workspace a persistent memory of accepted suggestions, rejected suggestions, explanations, and engineering conventions. The goal is to make future reviews more consistent with the team's own context—not to fine-tune or retrain the language model.

## Main capabilities

- **AI code review:** Groq analyses submitted code diffs and returns structured findings.
- **Memory before review:** Hindsight Recall retrieves relevant previous decisions and conventions from the selected workspace's memory bank.
- **Evidence-aware findings:** the review engine checks that memory IDs used as team-precedent evidence belong to the memories actually retrieved for that review.
- **Developer feedback:** developers can accept or reject findings and provide an explanation.
- **Persistent history:** PostgreSQL stores review sessions, findings, feedback, workspaces, and workspace membership.
- **Memory from feedback:** accepted/rejected decisions and their explanations are retained in Hindsight for use in later reviews.
- **Workspace isolation:** the backend resolves workspace membership from the authenticated user's claims and chooses the corresponding Hindsight bank on the server.
- **Review preferences:** users can select review focus areas, minimum severity, and response detail.

## How a review works

1. A signed-in developer selects a workspace and submits a code diff.
2. The API validates the Supabase access token and resolves the user's workspace membership.
3. MergeMind derives the Hindsight bank ID for that workspace on the server.
4. The review engine asks Hindsight Recall for relevant prior decisions using the filename and review context.
5. Retrieved memories are included in the Groq prompt. The prompt distinguishes directly supported team precedent from general best practice and instructs the model not to invent memory evidence.
6. The review engine validates evidence IDs against the retrieved memory set and filters findings according to the requested severity.
7. The completed review is stored in PostgreSQL.
8. The developer records an accepted/rejected decision and explanation. The feedback record is saved in PostgreSQL and then retained in the same workspace's Hindsight bank.
9. A later review in that workspace can recall the retained experience.

## Architecture

```mermaid
flowchart TD
    A[Developer / browser] --> B[Supabase Auth]
    B --> C[FastAPI API]
    C --> D[JWT validation and workspace membership]
    D --> E[Server-derived workspace Hindsight bank]
    E --> F[Hindsight Recall]
    F --> G[Groq code-review model]
    G --> H[Evidence ID validation]
    H --> I[PostgreSQL review history]
    I --> J[Developer accepts or rejects finding]
    J --> K[PostgreSQL feedback record]
    K --> L[Hindsight Retain]
    L --> F
```

### Technology stack

- Python 3.13
- FastAPI and Uvicorn
- Supabase Auth (JWT/JWKS verification)
- PostgreSQL with workspace-scoped access controls
- Hindsight Cloud / `hindsight_client`
- Groq API (`openai/gpt-oss-120b` in the current review engine)
- HTML, CSS, and JavaScript frontend
- pytest

## Workspace memory isolation

The application does not accept an arbitrary Hindsight bank ID from the browser. The backend resolves the workspace from the authenticated user's claims and membership, then derives the bank ID.

- The Legacy workspace uses the configured `HINDSIGHT_BANK_ID` (defaulting to `mergemind-team`).
- Other workspaces use a deterministic ID in the form `mergemind-ws-{workspace_uuid_without_hyphens}`.

A new workspace's memory bank is provisioned explicitly. Normal initialization checks that the selected bank exists; it does not silently create or modify a bank. PostgreSQL stores the workspace and membership relationships and applies row-level security to tenant data tables through the migration.

## Hindsight memory design

MergeMind uses two Hindsight operations in its active review-feedback cycle:

- **Recall:** before a review, the engine searches the selected workspace bank for memories relevant to the changed filename and review context. The returned memory text and IDs are passed into the Groq prompt.
- **Retain:** after developer feedback is saved, the feedback engine creates a memory containing the finding title, problem, recommendation, accepted/rejected decision, developer explanation, file name, context, and tags.

The `HindsightMemory` wrapper also exposes a `reflect()` method for synthesising patterns across accumulated memories. The current application has no active call site for `reflect()`, so it is **not presented as an implemented user-facing feature**. It is documented as a planned extension: a future Team Coding Insights view could use Reflect to summarise repeatedly confirmed conventions and recurring review patterns for the workspace.

**Learning model:** MergeMind uses retrieval-grounded adaptation. Developer feedback is retained as memory and relevant past experiences are supplied to Groq in later review prompts. The model's weights are not fine-tuned by developer feedback.

The active Retain-and-Recall loop is the implemented memory workflow shown in the hackathon demo. Reflect is part of the documented roadmap, not a claim about the current demo. See [`docs/HINDSIGHT_ARCHITECTURE.md`](docs/HINDSIGHT_ARCHITECTURE.md) and [`docs/HACKATHON_HINDSIGHT_EXPLANATION.md`](docs/HACKATHON_HINDSIGHT_EXPLANATION.md) for the technical explanation and judge-facing summary.

## Repository layout

```text
backend/
  app/
    auth.py                     Supabase JWT verification
    tenant_db.py                Authenticated workspace context
    database.py                 PostgreSQL persistence and queries
    main.py                     FastAPI routes and orchestration
    frontend.html               Browser application
    memory/
      hindsight_store.py        Workspace-scoped Hindsight wrapper
    review/
      review_engine.py          Recall, Groq review, evidence validation
      feedback_engine.py        Feedback-to-memory retention
  migrations/
    001_tenant_isolation.sql    Workspace tables, constraints and RLS
  tests/
    test_auth.py
    test_tenant_db.py
    test_hindsight_store.py
    test_evidence.py
```

## Local development setup

### Prerequisites

- Python 3.13 (or the Python version configured for the project)
- A PostgreSQL database, such as Supabase PostgreSQL
- A Supabase project for authentication
- A Groq API key
- A Hindsight instance and API key

### 1. Clone and install

```powershell
git clone https://github.com/Sadhiya0201/MergeMind.git
cd MergeMind
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Configure environment variables

Create a local `.env` file in the project root. Supply your own values; never commit this file.

```env
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_PUBLISHABLE_KEY=YOUR_SUPABASE_PUBLISHABLE_KEY
GROQ_API_KEY=YOUR_GROQ_API_KEY
HINDSIGHT_BASE_URL=YOUR_HINDSIGHT_BASE_URL
HINDSIGHT_API_KEY=YOUR_HINDSIGHT_API_KEY
HINDSIGHT_BANK_ID=mergemind-team
MERGEMIND_DATABASE_URL=YOUR_RUNTIME_POSTGRESQL_CONNECTION_STRING
DATABASE_URL=YOUR_DATABASE_CONNECTION_STRING
```

Use the database variable names expected by the database helpers in this repository and configure the runtime database role with the least privileges required by the application. Do not place service-role keys or database passwords in frontend code.

### 3. Apply the tenant-isolation migration

Back up the database first. For a new environment, review and apply `backend/migrations/001_tenant_isolation.sql` using the Supabase SQL editor or your controlled migration process. The migration is designed for Supabase Auth and the project's tenant tables. Do not re-run it blindly against an already migrated production database.

### 4. Start the application

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open http://127.0.0.1:8000 in your browser.

## API overview

The application exposes FastAPI endpoints for:

- Health and public frontend configuration.
- Workspace listing, workspace creation, and memory provisioning.
- Code review submission and developer feedback.
- Workspace review history, review details, and statistics.
- Hindsight memory recall and service-health checks.

Protected operations require a valid Supabase bearer token and a workspace context. Review and feedback operations additionally enforce the application's workspace role policy.

For the exact route signatures and request schemas, see `backend/app/main.py` and the generated FastAPI OpenAPI document at `/docs` while the application is running.

## Tests

The following selected test suites were executed successfully during project validation:

```powershell
python -m pytest -q backend/tests/test_auth.py backend/tests/test_tenant_db.py backend/tests/test_hindsight_store.py backend/tests/test_evidence.py
```

**Recorded result for that run: 28 passed.** The selected Python modules also passed `py_compile`.

This is not a claim that every test file or every external-service integration test has passed. Tests that make live Groq/Hindsight calls should be run only with test credentials and a controlled test environment.

## Current scope and limitations

- The current product reviews submitted diffs; automated GitHub pull-request webhooks and automatic merge actions are not part of the current scope.
- Developer feedback changes future review context through Hindsight retrieval; it does not fine-tune the Groq model.
- The `reflect()` wrapper is available, but no active review workflow currently invokes it.
- A controlled benchmark quantifying review quality with memory versus without memory remains future work.
- Email verification and delivery depend on the Supabase Auth email configuration and its configured SMTP limits.

## Security notes

- Keep `.env`, API keys, database connection strings, Supabase secret/service-role keys, SQL dumps, and local backups out of Git.
- Supabase JWTs are verified server-side using the project's JWKS endpoint, issuer, audience, expiry, subject, and authenticated role.
- Workspace selection and Hindsight bank selection are resolved server-side; clients must not be trusted to choose another tenant's memory bank.
- Apply database migrations only after taking a backup and reviewing the SQL.

## Hackathon demo suggestion

Use one workspace and a small, controlled code example:

1. Submit a diff that triggers a meaningful review finding.
2. Reject or accept one finding and provide a concrete team-specific explanation.
3. Show the feedback record in review history and the retained experience in Hindsight memory.
4. Submit a related diff in the same workspace.
5. Show that Hindsight Recall retrieves the earlier decision and that the review prompt receives the relevant context.

The before/after sequence makes the memory contribution visible to judges.

---

**MergeMind — Every review teaches. Every merge gets smarter.**
