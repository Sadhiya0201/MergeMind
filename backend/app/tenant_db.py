import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator, Mapping
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from fastapi import Depends, Header, HTTPException
from psycopg.rows import dict_row

from backend.app.auth import get_current_user


load_dotenv()


@dataclass(frozen=True)
class WorkspaceContext:
    """Verified identity and active workspace for one API request."""

    user_id: UUID
    workspace_id: UUID
    claims: Mapping[str, Any]


def get_runtime_database_url() -> str:
    """Return the restricted runtime connection string."""
    database_url = os.getenv("MERGEMIND_DATABASE_URL")

    if not database_url:
        raise RuntimeError("MERGEMIND_DATABASE_URL is not configured.")

    return database_url


def _validated_user_id(claims: Mapping[str, Any]) -> UUID:
    """Extract the user UUID from verified Supabase JWT claims."""
    if claims.get("role") != "authenticated":
        raise PermissionError("An authenticated user is required.")

    try:
        return UUID(str(claims["sub"]))
    except (KeyError, ValueError, TypeError, AttributeError) as exc:
        raise PermissionError("The authenticated user identity is invalid.") from exc


@contextmanager
def tenant_connection(
    claims: Mapping[str, Any],
    workspace_id: UUID | str | None = None,
) -> Iterator[psycopg.Connection]:
    """
    Open a short-lived tenant-scoped database transaction.

    The caller must supply claims returned by get_current_user.
    Workspace membership is checked by PostgreSQL under RLS.
    """
    user_id = _validated_user_id(claims)

    selected_workspace = None
    if workspace_id is not None:
        try:
            selected_workspace = UUID(str(workspace_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("Invalid workspace ID.") from exc

    with psycopg.connect(
        get_runtime_database_url(),
        connect_timeout=15,
        sslmode="require",
        row_factory=dict_row,
        application_name="mergemind-api",
    ) as connection:

        # All subsequent commands run within this transaction.
        connection.execute("SET LOCAL ROLE authenticated")

        # Only verified backend JWT claims are used.
        connection.execute(
            "SELECT set_config('request.jwt.claims', %s, true)",
            (json.dumps(dict(claims), separators=(",", ":")),),
        )

        connection.execute(
            "SELECT set_config('request.jwt.claim.sub', %s, true)",
            (str(user_id),),
        )

        if selected_workspace is not None:
            membership = connection.execute(
                """
                SELECT role
                FROM public.workspace_members
                WHERE workspace_id = %s
                  AND user_id = %s
                """,
                (selected_workspace, user_id),
            ).fetchone()

            if membership is None:
                raise PermissionError(
                    "The authenticated user is not a member of this workspace."
                )

            # Transaction-local setting: never persists into another request.
            connection.execute(
                "SELECT set_config('app.workspace_id', %s, true)",
                (str(selected_workspace),),
            )

        yield connection


def get_workspace_context(
    claims: dict[str, Any] = Depends(get_current_user),
    workspace_header: str = Header(..., alias="X-Workspace-ID"),
) -> WorkspaceContext:
    """
    Resolve and independently verify the workspace selected by the client.

    The header identifies a requested workspace, not an authorization grant.
    PostgreSQL membership verification determines whether access is allowed.
    """
    try:
        workspace_id = UUID(workspace_header)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="A valid X-Workspace-ID header is required.",
        ) from exc

    try:
        user_id = _validated_user_id(claims)

        # Verify membership in a short transaction.
        with tenant_connection(claims, workspace_id):
            pass

    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this workspace.",
        ) from exc

    except (RuntimeError, psycopg.Error) as exc:
        raise HTTPException(
            status_code=503,
            detail="Workspace authorization is temporarily unavailable.",
        ) from exc

    return WorkspaceContext(
        user_id=user_id,
        workspace_id=workspace_id,
        claims=dict(claims),
    )