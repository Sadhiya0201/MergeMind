# How MergeMind Uses Hindsight

## The problem

Engineering teams repeatedly review similar code patterns, but generic code-review tools often lack the context of a team's previous decisions. A suggestion that is useful for one codebase may be inappropriate for another, and developers can waste time explaining the same convention repeatedly.

MergeMind addresses this by giving each workspace persistent engineering memory. It remembers what developers accepted or rejected, together with the reasons, and makes relevant experiences available to later code reviews.

## What is implemented

MergeMind uses Hindsight as an active part of its review-feedback cycle through two operations:

1. **Recall before review.** After the authenticated request is resolved to a workspace, the backend derives that workspace's Hindsight bank ID. The review engine queries that bank using the changed filename and review context. Relevant memory text and IDs are included in the Groq review prompt.
2. **Retain after feedback.** When a developer accepts or rejects a finding and explains the decision, MergeMind first saves the structured feedback in PostgreSQL. It then retains a memory in the same workspace's Hindsight bank. The memory includes the finding, problem, recommendation, decision, explanation, filename, review document ID, context, and decision tags.

This creates a continuous cycle: prior team experience informs a new review, and the developer's response to that review becomes experience for a later one.

## Why Hindsight is central

Hindsight is not used only to store chat history. Its memories are retrieved before code analysis and are supplied as contextual evidence to the review model. The review prompt instructs the model not to invent team decisions, to label a finding as team precedent only when retrieved memory supports it, and to provide the corresponding evidence IDs. The review engine validates those IDs against the memories actually retrieved for that request.

The Groq model's weights are not fine-tuned by feedback. MergeMind improves the context available at inference time through retrieval-grounded adaptation.

## Workspace isolation

Hindsight memory is separated by workspace. The browser does not choose an arbitrary bank ID. The backend validates the Supabase access token, resolves the user's workspace membership, checks the caller's role, and derives the bank ID server-side. PostgreSQL remains the system of record for users' workspace membership, review sessions, and feedback. Hindsight stores reusable semantic experiences for the corresponding workspace.

## What judges can see in the demo

A clear demonstration should show the complete feedback loop:

1. Submit a code diff in a selected workspace and show the review findings.
2. Accept or reject one finding and enter a specific team-related explanation.
3. Show that the feedback was saved to PostgreSQL and successfully retained in the workspace's Hindsight bank.
4. Submit a related code diff in the same workspace.
5. Show the earlier decision returned by Hindsight Recall and explain how it is included in the next Groq prompt and reflected in the resulting review.

Use related examples and the same workspace so the memory connection is easy to understand. Do not claim a measured accuracy improvement unless a controlled benchmark has been performed.

## Current status of Reflect and future work

The Hindsight wrapper includes a `reflect()` method, but the current application does not call it in the active review workflow. Therefore, the current implementation should be described as **Recall before review and Retain after feedback**.

A planned enhancement is a workspace-level **Team Coding Insights** view. It could call Hindsight Reflect to synthesise recurring conventions and patterns from accumulated memories. The summary should separate repeatedly confirmed practices from isolated decisions and rejected suggestions, and should point back to supporting records. This is future work, not part of the current demo claim.

## Summary for judges

MergeMind turns code-review feedback into workspace-specific persistent memory. Hindsight Recall retrieves previous engineering decisions before a new review, and Hindsight Retain stores developers' accepted/rejected decisions and explanations after the review. Groq uses the recalled context to produce a more team-aware analysis, while PostgreSQL preserves the structured audit history. This is a persistent learning loop based on memory retrieval—not model fine-tuning.
