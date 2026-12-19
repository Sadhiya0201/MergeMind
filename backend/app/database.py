
import os
from contextlib import contextmanager
from typing import Any, Mapping
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from backend.app.tenant_db import WorkspaceContext, tenant_connection


load_dotenv()


def get_database_url() -> str:
    """Return the configured PostgreSQL connection string."""
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise RuntimeError("DATABASE_URL is missing from the environment.")

    return database_url


@contextmanager
def get_connection():
    """Open a secure PostgreSQL connection."""
    with psycopg.connect(
        get_database_url(),
        connect_timeout=15,
        sslmode="require",
        row_factory=dict_row,
    ) as connection:
        yield connection


def initialize_database() -> None:
    """Create the MergeMind tables if they do not already exist."""
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS review_sessions (
                document_id UUID PRIMARY KEY,
                filename TEXT NOT NULL,
                review_context TEXT NOT NULL DEFAULT '',
                code_diff TEXT NOT NULL,
                summary TEXT NOT NULL,
                findings JSONB NOT NULL DEFAULT '[]'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS review_feedback (
                id BIGSERIAL PRIMARY KEY,
                document_id UUID NOT NULL
                    REFERENCES review_sessions(document_id)
                    ON DELETE CASCADE,
                filename TEXT NOT NULL DEFAULT 'unknown',
                finding_title TEXT NOT NULL,
                finding_problem TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                decision TEXT NOT NULL
                    CHECK (decision IN ('accepted', 'rejected')),
                explanation TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_review_sessions_created_at
            ON review_sessions (created_at DESC)
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_review_feedback_document_id
            ON review_feedback (document_id)
        """)


def claim_initial_platform_owner(claims: Mapping[str, Any]) -> bool:
    """Attempt the one-time Legacy workspace owner assignment."""
    with tenant_connection(claims) as connection:
        row = connection.execute("""
            SELECT mergemind_private.claim_initial_platform_owner()
                AS claimed
        """).fetchone()

        return bool(row["claimed"])


def list_workspaces(claims: Mapping[str, Any]) -> list[dict]:
    """List workspaces belonging to the authenticated user."""
    user_id = UUID(str(claims["sub"]))

    with tenant_connection(claims) as connection:
        rows = connection.execute(
            """
            SELECT
                w.id,
                w.name,
                w.is_legacy,
                w.created_at,
                wm.role
            FROM public.workspace_members AS wm
            JOIN public.workspaces AS w
                ON w.id = wm.workspace_id
            WHERE wm.user_id = %s
            ORDER BY w.is_legacy DESC, w.created_at ASC
            """,
            (user_id,),
        ).fetchall()

        return [serialize_row(row) for row in rows]


def create_workspace(claims: Mapping[str, Any], name: str) -> str:
    """Create a workspace and make the authenticated user its owner."""
    with tenant_connection(claims) as connection:
        row = connection.execute(
            """
            SELECT mergemind_private.create_workspace(%s)
                AS workspace_id
            """,
            (name,),
        ).fetchone()

        return str(row["workspace_id"])


def save_review(
    workspace: WorkspaceContext,
    document_id: str,
    filename: str,
    context: str,
    diff: str,
    summary: str,
    findings: list[dict[str, Any]],
) -> None:
    """Save a completed code review in the verified workspace."""
    review_uuid = UUID(document_id)

    with tenant_connection(
        workspace.claims,
        workspace.workspace_id,
    ) as connection:
        connection.execute(
            """
            INSERT INTO public.review_sessions (
                document_id,
                workspace_id,
                filename,
                review_context,
                code_diff,
                summary,
                findings
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                review_uuid,
                workspace.workspace_id,
                filename,
                context,
                diff,
                summary,
                Jsonb(findings),
            ),
        )



def save_feedback(
    workspace: WorkspaceContext,
    document_id: str,
    filename: str,
    finding_title: str,
    finding_problem: str,
    recommendation: str,
    decision: str,
    explanation: str,
) -> int:
    """Save feedback only for a review in the verified workspace."""
    review_uuid = UUID(document_id)

    with tenant_connection(
        workspace.claims,
        workspace.workspace_id,
    ) as connection:
        row = connection.execute(
            """
            INSERT INTO public.review_feedback (
                workspace_id,
                document_id,
                filename,
                finding_title,
                finding_problem,
                recommendation,
                decision,
                explanation
            )
            SELECT
                r.workspace_id,
                r.document_id,
                %s,
                %s,
                %s,
                %s,
                %s,
                %s
            FROM public.review_sessions AS r
            WHERE r.document_id = %s
              AND r.workspace_id = %s
            RETURNING id
            """,
            (
                filename,
                finding_title,
                finding_problem,
                recommendation,
                decision,
                explanation,
                review_uuid,
                workspace.workspace_id,
            ),
        ).fetchone()

        if row is None:
            raise LookupError(
                "Review was not found in the active workspace."
            )

        return row["id"]



def get_reviews(
    workspace: WorkspaceContext,
    limit: int = 20,
    offset: int = 0,
) -> dict:
    """Return reviews from the active workspace only."""
    with tenant_connection(
        workspace.claims,
        workspace.workspace_id,
    ) as connection:
        total = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM public.review_sessions
            WHERE workspace_id = %s
            """,
            (workspace.workspace_id,),
        ).fetchone()["total"]

        rows = connection.execute(
            """
            SELECT
                r.document_id,
                r.filename,
                r.review_context,
                r.summary,
                r.findings,
                r.created_at,
                (
                    SELECT COUNT(*)
                    FROM public.review_feedback AS f
                    WHERE f.document_id = r.document_id
                      AND f.workspace_id = r.workspace_id
                ) AS feedback_count
            FROM public.review_sessions AS r
            WHERE r.workspace_id = %s
            ORDER BY r.created_at DESC
            LIMIT %s OFFSET %s
            """,
            (workspace.workspace_id, limit, offset),
        ).fetchall()

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "reviews": [serialize_row(row) for row in rows],
        }



def get_review(
    workspace: WorkspaceContext,
    document_id: str,
) -> dict | None:
    """Return a review and its feedback from the active workspace."""
    review_uuid = UUID(document_id)

    with tenant_connection(
        workspace.claims,
        workspace.workspace_id,
    ) as connection:
        review = connection.execute(
            """
            SELECT *
            FROM public.review_sessions
            WHERE document_id = %s
              AND workspace_id = %s
            """,
            (review_uuid, workspace.workspace_id),
        ).fetchone()

        if review is None:
            return None

        feedback = connection.execute(
            """
            SELECT
                id,
                finding_title,
                finding_problem,
                recommendation,
                decision,
                explanation,
                created_at
            FROM public.review_feedback
            WHERE document_id = %s
              AND workspace_id = %s
            ORDER BY created_at ASC
            """,
            (review_uuid, workspace.workspace_id),
        ).fetchall()

        result = serialize_row(review)
        result["feedback"] = [
            serialize_row(row) for row in feedback
        ]
        return result



def get_stats(workspace: WorkspaceContext) -> dict:
    """Return dashboard totals for the active workspace only."""
    with tenant_connection(
        workspace.claims,
        workspace.workspace_id,
    ) as connection:
        row = connection.execute(
            """
            SELECT
                COUNT(*) AS review_count,
                COALESCE(
                    SUM(jsonb_array_length(findings)), 0
                ) AS finding_count
            FROM public.review_sessions
            WHERE workspace_id = %s
            """,
            (workspace.workspace_id,),
        ).fetchone()

        feedback_count = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM public.review_feedback
            WHERE workspace_id = %s
            """,
            (workspace.workspace_id,),
        ).fetchone()["total"]

        return {
            "review_count": row["review_count"],
            "finding_count": row["finding_count"],
            "feedback_count": feedback_count,
        }



def serialize_row(row: dict) -> dict:
    """Convert database values into JSON-compatible values."""
    result = dict(row)

    for key, value in result.items():
        if hasattr(value, "isoformat"):
            result[key] = value.isoformat()
        elif isinstance(value, UUID):
            result[key] = str(value)

    return result
