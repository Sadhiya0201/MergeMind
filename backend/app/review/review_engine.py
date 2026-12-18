import json
import os

from dotenv import load_dotenv
from groq import Groq

from backend.app.memory.hindsight_store import HindsightMemory


load_dotenv()


class MergeMindReviewEngine:
    """Combines team memory and AI-powered code review."""

    SEVERITY_ORDER = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
        "info": 4,
    }

    DEFAULT_PREFERENCES = {
        "focus": ["security", "bugs", "performance", "reliability", "maintainability"],
        "minimum_severity": "info",
        "detail_level": "balanced",
    }

    def __init__(self):
        api_key = os.getenv("GROQ_API_KEY")

        if not api_key:
            raise ValueError("GROQ_API_KEY is missing from .env")

        self.llm = Groq(api_key=api_key)
        self.memory = HindsightMemory()
        self.memory.initialize()

        self.model = "openai/gpt-oss-120b"

    def verify_evidence(
        self,
        findings: list,
        memories: list[dict],
    ) -> list:
        """Verify evidence IDs belong to the current Hindsight retrieval results."""
        memory_by_id = {
            memory["id"]: memory
            for memory in memories
            if memory.get("id")
        }

        verified_findings = []

        for finding in findings:
            if not isinstance(finding, dict):
                continue

            if finding.get("basis") != "team_precedent":
                finding["basis"] = "general_best_practice"
                finding["evidence_ids"] = []
                finding["historical_evidence"] = []
                verified_findings.append(finding)
                continue

            evidence_ids = finding.get("evidence_ids")
            if not isinstance(evidence_ids, list):
                evidence_ids = []

            valid_ids = list(
                dict.fromkeys(
                    evidence_id
                    for evidence_id in evidence_ids
                    if isinstance(evidence_id, str)
                    and evidence_id in memory_by_id
                )
            )

            if not valid_ids:
                finding["basis"] = "general_best_practice"
                finding["evidence_ids"] = []
                finding["historical_evidence"] = []
            else:
                finding["evidence_ids"] = valid_ids
                finding["historical_evidence"] = [
                    memory_by_id[evidence_id]["text"]
                    for evidence_id in valid_ids
                ]

            verified_findings.append(finding)

        return verified_findings

    def review_diff(
        self,
        diff: str,
        filename: str = "unknown",
        context: str = "",
        preferences: dict | None = None,
    ) -> dict:
        """Review a code diff using relevant team memories and saved preferences."""
        if not diff or not diff.strip():
            raise ValueError("The code diff cannot be empty.")

        selected = {**self.DEFAULT_PREFERENCES, **(preferences or {})}
        focus = selected.get("focus") or self.DEFAULT_PREFERENCES["focus"]
        minimum_severity = selected.get("minimum_severity", "info")
        detail_level = selected.get("detail_level", "balanced")

        # The API validates these values. Keep safe fallbacks for direct callers.
        allowed_focus = {"security", "bugs", "performance", "reliability", "maintainability"}
        focus = [item for item in focus if item in allowed_focus]
        if not focus:
            focus = self.DEFAULT_PREFERENCES["focus"]
        if minimum_severity not in self.SEVERITY_ORDER:
            minimum_severity = "info"
        detail_guidance = {
            "concise": "Keep the summary and finding explanations brief. Include the essential problem and actionable fix.",
            "balanced": "Provide clear explanations and practical recommendations without unnecessary length.",
            "detailed": "Provide thorough reasoning, relevant impact, and specific actionable recommendations.",
        }.get(detail_level, "Provide clear explanations and practical recommendations without unnecessary length.")

        query = (
            f"Relevant team conventions and previous review decisions "
            f"for changes in {filename}. Review context: {context}"
        )
        recalled = self.memory.recall(query, max_tokens=2048)
        memories = []

        for item in getattr(recalled, "results", []):
            memory_id = getattr(item, "id", None)
            memory_text = getattr(item, "text", None)
            if isinstance(memory_id, str) and isinstance(memory_text, str):
                memories.append({
                    "id": memory_id,
                    "text": memory_text,
                    "type": getattr(item, "type", None),
                    "document_id": getattr(item, "document_id", None),
                    "tags": getattr(item, "tags", None),
                    "context": getattr(item, "context", None),
                })

        memory_context = (
            json.dumps(memories, indent=2, ensure_ascii=False)
            if memories
            else "No relevant historical team decisions were found."
        )

        system_prompt = f"""
You are MergeMind, a careful AI code review assistant.

Review the supplied code diff for genuine issues. Prioritize these review areas:
{", ".join(focus)}.

Minimum severity requested: {minimum_severity}.
Detail level: {detail_level}. {detail_guidance}

Rules:
1. Never invent historical team decisions.
2. Use team_precedent only when supplied memory directly supports the finding.
3. For team_precedent, include the exact ID of every supporting memory in evidence_ids.
4. Never invent or modify evidence IDs.
5. If evidence is missing, indirect, or irrelevant, use general_best_practice and an empty evidence_ids array.
6. Rejected developer feedback is not automatically a universal rule. Respect its original context and scope.
7. Do not report merely stylistic preferences as bugs.
8. Avoid duplicate or speculative findings.
9. Use null for uncertain line numbers.
10. Return only valid JSON.
11. Do not include findings below the requested minimum severity.
12. If an issue does not fit the selected review areas, do not include it unless it is a clear critical security or correctness risk.

Use this structure:
{{
  "summary": "Short review summary",
  "findings": [
    {{
      "severity": "critical, high, medium, low, or info",
      "title": "Short finding title",
      "file": "Filename",
      "line": null,
      "problem": "What is wrong",
      "recommendation": "How to fix it",
      "basis": "team_precedent or general_best_practice",
      "evidence_ids": []
    }}
  ]
}}

If there are no genuine findings, return an empty findings array.
"""

        user_prompt = f"""
FILENAME:
{filename}

ADDITIONAL CONTEXT:
{context or "No additional context supplied."}

REVIEW PREFERENCES:
Focus areas: {", ".join(focus)}
Minimum severity: {minimum_severity}
Detail level: {detail_level}

RETRIEVED TEAM MEMORIES:
{memory_context}

CODE DIFF:
{diff}
"""

        response = self.llm.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            max_completion_tokens=1500,
        )

        content = response.choices[0].message.content
        if not content:
            raise ValueError("Groq returned an empty review response.")

        try:
            review = json.loads(content)
        except json.JSONDecodeError as error:
            raise ValueError("Groq returned an invalid JSON review.") from error

        if not isinstance(review, dict):
            raise ValueError("The review response must be a JSON object.")

        findings = review.get("findings")
        if not isinstance(findings, list):
            raise ValueError("The review must contain a findings list.")

        verified = self.verify_evidence(findings, memories)
        minimum_rank = self.SEVERITY_ORDER[minimum_severity]
        review["findings"] = [
            finding
            for finding in verified
            if self.SEVERITY_ORDER.get(str(finding.get("severity", "info")).lower(), 4)
            <= minimum_rank
        ]
        return review

    def close(self):
        """Close both service connections."""
        try:
            self.llm.close()
        finally:
            self.memory.close()
