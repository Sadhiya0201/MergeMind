# MergeMind — Hindsight Memory Architecture

## 1. Purpose

MergeMind is an AI code-review application designed to preserve engineering decisions across reviews. Hindsight provides the persistent memory layer. The memory is intended to capture what a team accepted, what it rejected, and why, then make relevant experiences available when similar code is reviewed later.

The core idea is not to train or fine-tune the language model. MergeMind improves the context supplied to the model by retrieving relevant workspace memories at review time.

## 2. High-level architecture

```mermaid
flowchart TD
    U[Developer] --> UI[MergeMind web frontend]
    UI --> AUTH[Supabase Auth access token]
    UI --> API[FastAPI backend]
    AUTH --> API
    API --> CTX[Verify JWT and resolve workspace membership]
    CTX --> BANK[Derive workspace-specific Hindsight bank ID]
    BANK --> REC[Hindsight Recall]
    REC --> PROMPT[Build review prompt with retrieved memories]
    PROMPT --> LLM[Groq code-review model]
    LLM --> VERIFY[Validate evidence IDs and finding structure]
    VERIFY --> PG[PostgreSQL review history]
    PG --> UI
    UI --> FB[Developer accepts/rejects and explains]
    FB --> PGFB[PostgreSQL feedback record]
    PGFB --> RET[Hindsight Retain]
    RET --> BANK
```

## 3. Workspace-to-bank mapping

Every review and feedback request receives a workspace context derived from the authenticated Supabase user and membership checks. The browser does not provide a trusted Hindsight bank ID.

The backend calls `bank_id_for_workspace()` in `backend/app/memory/hindsight_store.py`:

- Legacy workspace: uses `HINDSIGHT_BANK_ID`, default `mergemind-team`.
- Non-Legacy workspace: uses `mergemind-ws-{workspace_uuid.hex}`.

This deterministic mapping ensures that requests resolved to the same workspace use the same Hindsight bank. Different workspace UUIDs map to different bank IDs.

New workspace bank provisioning is explicit through `HindsightMemory.provision()`. The normal `initialize()` method calls `get_bank_config()` to check an existing bank; constructing a memory client does not create a bank implicitly.

PostgreSQL remains the source of truth for workspace membership and review/feedback records. The tenant migration adds workspace relationships, constraints, and row-level security policies to the application tables. Hindsight stores the reusable semantic experiences associated with each workspace.

## 4. Review-time Recall

The review endpoint in `backend/app/main.py` performs the following steps:

1. Requires a `WorkspaceContext` from the authentication and tenant dependency.
2. Resolves the workspace metadata and bank ID on the server.
3. Checks that the caller has a review-capable workspace role.
4. Creates `MergeMindReviewEngine(bank_id=bank_id)`.
5. Calls `review_diff()` with the filename, diff, context, and review preferences.

Inside `backend/app/review/review_engine.py`, the engine constructs a natural-language query from the filename and review context, then calls:

```python
recalled = self.memory.recall(query, max_tokens=2048)
```

The engine extracts each returned memory's ID, text, type, document ID, tags, and context. It serializes these memories into the prompt sent to Groq.

The prompt explicitly instructs the model to:

- Never invent historical team decisions.
- Use `team_precedent` only when supplied memory directly supports the finding.
- Include the exact supporting memory IDs in `evidence_ids`.
- Use `general_best_practice` with an empty evidence list when memory evidence is missing or irrelevant.
- Treat rejected feedback as contextual evidence, not as a universal rule.

After Groq returns structured JSON, the review engine calls `verify_evidence()` against the retrieved memory collection and applies the requested severity threshold. This step is important: the model cannot make an arbitrary memory ID valid simply by putting it in the response.

The API then persists the review session and findings in PostgreSQL, associated with the resolved workspace.

## 5. Feedback-time Retain

When a developer accepts or rejects a finding, the feedback endpoint in `backend/app/main.py`:

1. Resolves the same authenticated workspace and its Hindsight bank ID.
2. Checks the caller's workspace role.
3. Persists the feedback record in PostgreSQL.
4. Creates `MergeMindFeedback(bank_id=bank_id)` and calls `record_feedback()` to retain the experience in Hindsight.

`backend/app/review/feedback_engine.py` builds a memory containing:

- Finding title.
- Problem identified by the reviewer.
- Suggested recommendation.
- Developer decision (`accepted` or `rejected`).
- Developer explanation.
- File name and review document ID.
- Context and tags such as `developer-feedback`, `decision-accepted` or `decision-rejected`, and `code-review`.

The memory is sent through `HindsightMemory.remember()`, which calls the Hindsight client's `retain()` operation using the selected workspace bank.

### Persistence and partial-failure behaviour

PostgreSQL feedback is saved before the application attempts Hindsight retention. If Hindsight synchronization fails, the PostgreSQL feedback record remains saved and the API reports a memory synchronization failure state rather than treating the database record as lost. This preserves the structured audit record even when the external memory service is temporarily unavailable.

## 6. What “learning” means in MergeMind

MergeMind's learning loop is retrieval-grounded:

- Feedback is retained as durable memory.
- A later review recalls relevant retained experiences.
- The review prompt includes those experiences as context.
- The LLM uses that context when producing the next review.

The Groq model's weights are not updated by this process. The application changes the evidence and context supplied to the model, not the model's trained parameters.

A strong hackathon demonstration should show the loop rather than merely showing a successful Hindsight connection:

1. Make a first review produce a finding.
2. Reject or accept it and provide a team-specific explanation.
3. Confirm the feedback is present in PostgreSQL and the experience is retained in the workspace's Hindsight bank.
4. Submit a related code diff in the same workspace.
5. Show Recall returning the earlier experience and show how that context is included in the second review prompt/result.

For a fair comparison, use the same workspace and related examples. Do not claim a measured accuracy improvement unless a controlled evaluation has been run.

## 7. Reflect support and current status

`HindsightMemory` exposes a `reflect(query, budget)` wrapper that calls the Hindsight client's `reflect()` method. However, the current application code search found no active `.reflect()` call site outside the wrapper itself.

Therefore, Reflect is available as an extension point but is **not currently part of the active review-feedback loop**. The implemented workflow for the hackathon demonstration is Recall before review and Retain after feedback. This already makes Hindsight central to the product: memory is retrieved to contextualise a review and new developer decisions are stored for later retrieval.

### Planned future enhancement: Team Coding Insights with Reflect

A future MergeMind release can add a workspace-level **Team Coding Insights** view. A user could request a synthesis such as: “What code-review conventions has this team consistently reinforced?” MergeMind would call Hindsight Reflect over that workspace's accumulated memories and present a concise summary of recurring patterns. The feature should distinguish repeatedly confirmed conventions from one-off decisions and rejected suggestions, preserve context, and link conclusions to supporting review or memory records where possible.

This is a roadmap item, not a feature to claim as implemented in the current hackathon build. The hackathon brief asks teams to use Hindsight and make persistent memory central and visible; the current Retain-and-Recall cycle is the implemented evidence for that requirement. Reflect can be discussed honestly as the next step for synthesising the knowledge collected by that cycle.

## 8. Security and isolation boundaries

- Supabase access tokens are verified on the backend using the configured Supabase JWKS, issuer, audience, expiry, subject, and authenticated role.
- Workspace membership is checked server-side before review and feedback operations.
- Workspace IDs are resolved to Hindsight bank IDs server-side; the client cannot select an arbitrary bank.
- PostgreSQL tenant tables use the tenant-isolation migration's constraints and row-level security policies.
- The Hindsight API key and Groq API key remain server-side and must not be exposed in the browser or committed to Git.

Hindsight bank separation is an additional memory boundary. It complements rather than replaces PostgreSQL authorization checks.

## 9. Data responsibility split

| Component | Responsibility |
|---|---|
| Supabase Auth | User identity and signed access tokens |
| FastAPI / tenant dependency | Token validation, workspace resolution and role checks |
| PostgreSQL | Workspaces, memberships, review sessions, findings, feedback and chronological records |
| Hindsight | Semantic memory of review decisions and developer explanations |
| Groq | Code-diff reasoning and structured review generation using retrieved context |
| Frontend | Workspace selection, diff submission, findings, feedback, history and memory exploration |

## 10. Relevant implementation files

| File | Role in the memory architecture |
|---|---|
| `backend/app/memory/hindsight_store.py` | Bank ID mapping, provisioning, initialization, retain, recall and reflect wrappers |
| `backend/app/review/review_engine.py` | Recall-before-review, prompt assembly and evidence validation |
| `backend/app/review/feedback_engine.py` | Converts developer feedback into retained Hindsight experiences |
| `backend/app/tenant_db.py` | Validates workspace context and membership for PostgreSQL operations |
| `backend/app/auth.py` | Verifies Supabase JWTs |
| `backend/app/main.py` | Coordinates workspace resolution, review persistence and feedback retention |
| `backend/app/database.py` | PostgreSQL persistence and workspace-scoped queries |
| `backend/migrations/001_tenant_isolation.sql` | Tenant schema, relationships and row-level security |

## 11. Hindsight references

- [Hindsight documentation](https://hindsight.vectorize.io/)
- [Hindsight Recall documentation](https://docs.hindsight.ai/cloud/recall/)
- [Hindsight Cloud API examples: Retain, Recall and Reflect](https://docs.hindsight.ai/cloud/curl-examples/)
- [Hindsight GitHub repository](https://github.com/vectorize-io/hindsight)

---

**Summary:** MergeMind uses Hindsight as a workspace-scoped persistent engineering memory. Recall provides context before code review; Retain stores developer decisions after review. PostgreSQL preserves the authoritative structured history, while Hindsight makes prior experiences reusable by future reviews.
