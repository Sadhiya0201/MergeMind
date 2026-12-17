
import os
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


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


def save_review(
    document_id: str,
    filename: str,
    context: str,
    diff: str,
    summary: str,
    findings: list[dict[str, Any]],
) -> None:
    """Save a completed code review."""
    review_uuid = UUID(document_id)

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO review_sessions (
                document_id,
                filename,
                review_context,
                code_diff,
                summary,
                findings
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                review_uuid,
                filename,
                context,
                diff,
                summary,
                Jsonb(findings),
            ),
        )


def save_feedback(
    document_id: str,
    filename: str,
    finding_title: str,
    finding_problem: str,
    recommendation: str,
    decision: str,
    explanation: str,
) -> int:
    """Save developer feedback and return its database ID."""
    review_uuid = UUID(document_id)

    with get_connection() as connection:
        row = connection.execute(
            """
            INSERT INTO review_feedback (
                document_id,
                filename,
                finding_title,
                finding_problem,
                recommendation,
                decision,
                explanation
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                review_uuid,
                filename,
                finding_title,
                finding_problem,
                recommendation,
                decision,
                explanation,
            ),
        ).fetchone()

        return row["id"]


def get_reviews(limit: int = 20, offset: int = 0) -> dict:
    """Return reviews in reverse chronological order."""
    with get_connection() as connection:
        total = connection.execute(
            "SELECT COUNT(*) AS total FROM review_sessions"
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
                    FROM review_feedback f
                    WHERE f.document_id = r.document_id
                ) AS feedback_count
            FROM review_sessions r
            ORDER BY r.created_at DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        ).fetchall()

        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "reviews": [serialize_row(row) for row in rows],
        }


def get_review(document_id: str) -> dict | None:
    """Return one review, including its original diff and feedback."""
    review_uuid = UUID(document_id)

    with get_connection() as connection:
        review = connection.execute(
            """
            SELECT *
            FROM review_sessions
            WHERE document_id = %s
            """,
            (review_uuid,),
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
            FROM review_feedback
            WHERE document_id = %s
            ORDER BY created_at ASC
            """,
            (review_uuid,),
        ).fetchall()

        result = serialize_row(review)
        result["feedback"] = [serialize_row(row) for row in feedback]
        return result


def get_stats() -> dict:
    """Return persistent dashboard totals."""
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT
                COUNT(*) AS review_count,
                COALESCE(
                    SUM(jsonb_array_length(findings)), 0
                ) AS finding_count
            FROM review_sessions
            """
        ).fetchone()

        feedback_count = connection.execute(
            "SELECT COUNT(*) AS total FROM review_feedback"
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
