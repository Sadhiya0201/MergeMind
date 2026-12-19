import os
import re
from typing import Any
from uuid import UUID

from dotenv import load_dotenv
from hindsight_client import Hindsight


load_dotenv()


LEGACY_BANK_ID = "mergemind-team"

WORKSPACE_MEMORY_MISSION = (
    "Remember this workspace's historical code review decisions, "
    "accepted suggestions, rejected suggestions, coding conventions, "
    "and the reasons behind them. Distinguish confirmed preferences "
    "from isolated decisions and preserve decision context."
)


def bank_id_for_workspace(
    workspace_id: UUID | str,
    *,
    is_legacy: bool = False,
) -> str:
    """Return the server-controlled Hindsight bank ID for a workspace."""

    if is_legacy:
        bank_id = os.getenv("HINDSIGHT_BANK_ID", LEGACY_BANK_ID).strip()
        if not bank_id:
            raise ValueError("The Legacy Hindsight bank ID is empty.")
        return bank_id

    try:
        normalized_id = UUID(str(workspace_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("A valid workspace UUID is required.") from exc

    return f"mergemind-ws-{normalized_id.hex}"


class HindsightMemory:
    """Provides memory operations for one explicitly selected workspace."""

    def __init__(self, bank_id: str):
        base_url = os.getenv("HINDSIGHT_BASE_URL")
        api_key = os.getenv("HINDSIGHT_API_KEY")

        if not base_url or not api_key:
            raise ValueError(
                "HINDSIGHT_BASE_URL and HINDSIGHT_API_KEY "
                "must be configured in .env"
            )

        if (
            not isinstance(bank_id, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", bank_id)
        ):
            raise ValueError("A valid, explicit Hindsight bank ID is required.")

        self.bank_id = bank_id

        self.client = Hindsight(
            base_url=base_url,
            api_key=api_key,
            timeout=60.0,
        )

    def initialize(self) -> Any:
        """Verify an existing bank without creating or modifying it."""

        return self.client.get_bank_config(self.bank_id)

    def provision(self) -> Any:
        """Explicitly create the bank for a newly created workspace."""

        return self.client.create_bank(
            bank_id=self.bank_id,
            name="MergeMind Workspace Memory",
            mission=WORKSPACE_MEMORY_MISSION,
        )

    def remember(
        self,
        content: str,
        document_id: str,
        context: str,
        tags: list[str] | None = None,
    ) -> Any:
        """Store a code-review experience in this workspace's bank."""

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
        """Retrieve historical decisions from this workspace's bank."""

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
        """Summarize conventions learned within this workspace."""

        result = self.client.reflect(
            bank_id=self.bank_id,
            query=query,
            budget=budget,
        )

        return result.text

    def close(self) -> None:
        """Close the Hindsight client connection."""

        self.client.close()