
from backend.app.memory.hindsight_store import HindsightMemory


class MergeMindFeedback:
    """Stores developer feedback as team review experiences."""

    VALID_DECISIONS = {"accepted", "rejected"}

    def __init__(self):
        self.memory = HindsightMemory()
        self.memory.initialize()

    def record_feedback(
        self,
        finding_title: str,
        finding_problem: str,
        recommendation: str,
        decision: str,
        explanation: str,
        document_id: str,
        filename: str = "unknown",
    ):
        """Store an accepted or rejected review suggestion."""

        decision = decision.strip().lower()

        if decision not in self.VALID_DECISIONS:
            raise ValueError(
                "Decision must be either 'accepted' or 'rejected'."
            )

        required_fields = {
            "finding_title": finding_title,
            "finding_problem": finding_problem,
            "recommendation": recommendation,
            "explanation": explanation,
            "document_id": document_id,
        }

        for field, value in required_fields.items():
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} cannot be empty.")

        content = (
            f"The AI reviewer identified: {finding_title}. "
            f"Problem: {finding_problem}. "
            f"Recommendation: {recommendation}. "
            f"The developer {decision.upper()} this suggestion. "
            f"Developer explanation: {explanation}. "
            f"File: {filename}."
        )

        context = (
            f"Developer feedback on an AI code review suggestion. "
            f"Decision: {decision}. "
            f"File: {filename}."
        )

        tags = [
            "developer-feedback",
            f"decision-{decision}",
            "code-review",
        ]

        return self.memory.remember(
            content=content,
            document_id=document_id,
            context=context,
            tags=tags,
        )

    def close(self):
        """Close the Hindsight connection."""
        self.memory.close()
