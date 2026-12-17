
import os
from typing import Any

from dotenv import load_dotenv
from hindsight_client import Hindsight


load_dotenv()


class HindsightMemory:
    """Manages MergeMind's persistent team code-review memory."""

    def __init__(self):
        base_url = os.getenv("HINDSIGHT_BASE_URL")
        api_key = os.getenv("HINDSIGHT_API_KEY")

        if not base_url or not api_key:
            raise ValueError(
                "HINDSIGHT_BASE_URL and HINDSIGHT_API_KEY "
                "must be configured in .env"
            )

        self.bank_id = os.getenv(
            "HINDSIGHT_BANK_ID",
            "mergemind-team"
        )

        self.client = Hindsight(
            base_url=base_url,
            api_key=api_key,
            timeout=60.0,
        )

    def initialize(self) -> Any:
        """Create the team's memory bank."""

        return self.client.create_bank(
            bank_id=self.bank_id,
            name="MergeMind Team Memory",
            mission=(
                "Remember a software team's historical code review "
                "decisions, accepted suggestions, rejected suggestions, "
                "coding conventions, and the reasons behind them. "
                "Distinguish confirmed team preferences from isolated "
                "decisions and preserve the context of each decision."
            ),
        )

    def remember(
        self,
        content: str,
        document_id: str,
        context: str,
        tags: list[str] | None = None,
    ) -> Any:
        """Store a code-review experience in Hindsight."""

        return self.client.retain(
            bank_id=self.bank_id,
            content=content,
            context=context,
            document_id=document_id,
            tags=tags,
        )

    def recall(
        self,
        query: str,
        max_tokens: int = 2048,
    ) -> Any:
        """Retrieve relevant historical team decisions."""

        return self.client.recall(
            bank_id=self.bank_id,
            query=query,
            max_tokens=max_tokens,
            budget="mid",
        )

    def reflect(
        self,
        query: str,
        budget: str = "low",
    ) -> str:
        """Generate a summary of the team's learned conventions."""

        result = self.client.reflect(
            bank_id=self.bank_id,
            query=query,
            budget=budget,
        )

        return result.text

    def close(self) -> None:
        """Close the Hindsight client connection."""

        self.client.close()
