import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from groq import Groq
from pydantic import BaseModel, Field

from backend.app.database import (
    get_review,
    get_reviews,
    get_stats,
    initialize_database,
    save_feedback,
    save_review,
)
from backend.app.review.review_engine import MergeMindReviewEngine
from backend.app.review.feedback_engine import MergeMindFeedback
from backend.app.memory.hindsight_store import HindsightMemory


load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mergemind")

app = FastAPI(
    title="MergeMind",
    description="AI code review with persistent team memory",
    version="1.2.0",
)

FRONTEND_FILE = Path(__file__).resolve().parent / "frontend.html"


class ReviewPreferences(BaseModel):
    focus: list[
        Literal["security", "bugs", "performance", "reliability", "maintainability"]
    ] = Field(
        default_factory=lambda: [
            "security", "bugs", "performance", "reliability", "maintainability"
        ],
        min_length=1,
        max_length=5,
    )
    minimum_severity: Literal["critical", "high", "medium", "low", "info"] = "info"
    detail_level: Literal["concise", "balanced", "detailed"] = "balanced"


class ReviewRequest(BaseModel):
    diff: str = Field(min_length=1, max_length=20000)
    filename: str = Field(default="unknown", max_length=255)
    context: str = Field(default="", max_length=2000)
    preferences: ReviewPreferences = Field(default_factory=ReviewPreferences)


class FeedbackRequest(BaseModel):
    finding_title: str = Field(min_length=1, max_length=500)
    finding_problem: str = Field(min_length=1, max_length=3000)
    recommendation: str = Field(min_length=1, max_length=3000)
    decision: Literal["accepted", "rejected"]
    explanation: str = Field(min_length=1, max_length=2000)
    document_id: str = Field(min_length=1, max_length=100)
    filename: str = Field(default="unknown", max_length=255)


@app.on_event("startup")
def startup():
    """Prepare the PostgreSQL tables before accepting requests."""
    initialize_database()
    logger.info("MergeMind PostgreSQL tables are ready.")


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "application": "MergeMind",
    }


@app.get("/api/health/database")
def database_health():
    try:
        stats = get_stats()
        return {
            "status": "connected",
            "database": "PostgreSQL",
            "counts": stats,
        }
    except Exception as error:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=503,
            detail="PostgreSQL is unavailable.",
        ) from error


def check_groq_service() -> dict:
    """Check Groq API access without generating or billing for a completion."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"status": "not_configured", "message": "GROQ_API_KEY is not configured on the server."}

    client = None
    try:
        client = Groq(api_key=api_key, timeout=12.0, max_retries=0)
        client.models.list()
        return {"status": "connected", "message": "Groq API responded successfully."}
    except Exception:
        logger.exception("Groq service health check failed")
        return {"status": "unavailable", "message": "Groq API could not be reached or rejected the configured credentials."}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.exception("Could not close Groq health-check client")


def check_hindsight_service() -> dict:
    """Check Hindsight by initializing the configured bank and performing recall."""
    if not os.getenv("HINDSIGHT_BASE_URL") or not os.getenv("HINDSIGHT_API_KEY"):
        return {"status": "not_configured", "message": "Hindsight credentials are not configured on the server."}

    memory = None
    try:
        memory = HindsightMemory()
        memory.initialize()
        memory.recall("MergeMind service connectivity check", max_tokens=32)
        return {"status": "connected", "message": "Hindsight memory bank responded successfully."}
    except Exception:
        logger.exception("Hindsight service health check failed")
        return {"status": "unavailable", "message": "Hindsight could not be reached or the configured memory bank is unavailable."}
    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close Hindsight health-check client")


@app.get("/api/health/services")
def services_health():
    """Return live status checks without exposing server-side credentials."""
    try:
        get_stats()
        postgres = {"status": "connected", "message": "PostgreSQL responded successfully."}
    except Exception:
        logger.exception("PostgreSQL service health check failed")
        postgres = {"status": "unavailable", "message": "PostgreSQL could not be reached."}

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": {
            "groq": check_groq_service(),
            "hindsight": check_hindsight_service(),
            "postgresql": postgres,
        },
    }


@app.post("/api/review")
def review_code(request: ReviewRequest):
    engine = None

    try:
        engine = MergeMindReviewEngine()

        result = engine.review_diff(
            diff=request.diff,
            filename=request.filename,
            context=request.context,
            preferences=request.preferences.model_dump(),
        )

        summary = result.get("summary", "Review completed.")
        findings = result["findings"]
        document_id = str(uuid.uuid4())

        # Save the completed review before reporting success.
        save_review(
            document_id=document_id,
            filename=request.filename,
            context=request.context,
            diff=request.diff,
            summary=summary,
            findings=findings,
        )

        return {
            "document_id": document_id,
            "summary": summary,
            "findings": findings,
            "saved": True,
            "preferences_applied": request.preferences.model_dump(),
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error

    except Exception as error:
        logger.exception("Code review or review persistence failed")
        raise HTTPException(
            status_code=502,
            detail=(
                "The review could not be completed or saved. "
                "Check service configuration and try again."
            ),
        ) from error

    finally:
        if engine is not None:
            try:
                engine.close()
            except Exception:
                logger.exception("Could not close review engine")


@app.post("/api/feedback")
def submit_feedback(request: FeedbackRequest):
    # Validate that the supplied document ID is a valid UUID.
    try:
        uuid.UUID(request.document_id)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid review document ID.",
        ) from error

    # PostgreSQL is the permanent record of developer feedback.
    try:
        feedback_id = save_feedback(
            document_id=request.document_id,
            filename=request.filename,
            finding_title=request.finding_title,
            finding_problem=request.finding_problem,
            recommendation=request.recommendation,
            decision=request.decision,
            explanation=request.explanation,
        )
    except Exception as error:
        logger.exception("Could not save feedback in PostgreSQL")
        raise HTTPException(
            status_code=502,
            detail=(
                "Feedback could not be saved. "
                "Make sure the review exists and try again."
            ),
        ) from error

    # Hindsight is the semantic memory layer. A Hindsight failure
    # must not erase the permanent PostgreSQL feedback record.
    memory_status = "saved"
    feedback = None

    try:
        feedback = MergeMindFeedback()
        feedback.record_feedback(
            finding_title=request.finding_title,
            finding_problem=request.finding_problem,
            recommendation=request.recommendation,
            decision=request.decision,
            explanation=request.explanation,
            document_id=request.document_id,
            filename=request.filename,
        )
    except Exception:
        memory_status = "sync_failed"
        logger.exception(
            "Feedback was saved in PostgreSQL but Hindsight sync failed"
        )
    finally:
        if feedback is not None:
            try:
                feedback.close()
            except Exception:
                logger.exception("Could not close feedback connection")

    return {
        "status": "saved",
        "feedback_id": feedback_id,
        "memory_status": memory_status,
        "message": (
            "Feedback saved to review history and team memory."
            if memory_status == "saved"
            else (
                "Feedback saved to review history, but team memory "
                "could not be updated. The database record is safe."
            )
        ),
    }


@app.get("/api/reviews")
def review_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    try:
        return get_reviews(limit=limit, offset=offset)
    except Exception as error:
        logger.exception("Could not retrieve review history")
        raise HTTPException(
            status_code=503,
            detail="Review history is temporarily unavailable.",
        ) from error


@app.get("/api/reviews/{document_id}")
def review_detail(document_id: str):
    try:
        result = get_review(document_id)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid review document ID.",
        ) from error
    except Exception as error:
        logger.exception("Could not retrieve review details")
        raise HTTPException(
            status_code=503,
            detail="Review details are temporarily unavailable.",
        ) from error

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Review not found.",
        )

    return result


@app.get("/api/stats")
def dashboard_stats():
    try:
        return get_stats()
    except Exception as error:
        logger.exception("Could not retrieve dashboard statistics")
        raise HTTPException(
            status_code=503,
            detail="Dashboard statistics are temporarily unavailable.",
        ) from error


def serialize_memory_item(item) -> dict:
    """Convert a Hindsight recall result to a JSON-compatible object."""
    result = {}

    fields = [
        "id",
        "text",
        "type",
        "document_id",
        "context",
        "tags",
        "occurred_start",
        "occurred_end",
        "mentioned_at",
        "entities",
        "scores",
    ]

    for field in fields:
        value = getattr(item, field, None)

        if value is None:
            continue

        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        elif hasattr(value, "isoformat"):
            value = value.isoformat()

        result[field] = value

    return result


@app.get("/api/memories/recall")
def recall_team_memories(
    q: str = Query(
        default="team code review decisions and coding conventions",
        min_length=2,
        max_length=500,
    ),
):
    memory = None

    try:
        memory = HindsightMemory()
        memory.initialize()

        recalled = memory.recall(q, max_tokens=2048)

        items = [
            serialize_memory_item(item)
            for item in getattr(recalled, "results", [])
        ]

        return {
            "query": q,
            "count": len(items),
            "memories": items,
        }

    except Exception as error:
        logger.exception("Hindsight memory retrieval failed")
        raise HTTPException(
            status_code=502,
            detail="Team memory could not be retrieved.",
        ) from error

    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close memory connection")


@app.get("/", response_class=HTMLResponse)
def home():
    if not FRONTEND_FILE.is_file():
        raise HTTPException(
            status_code=500,
            detail="The MergeMind frontend file could not be found.",
        )

    return FRONTEND_FILE.read_text(encoding="utf-8")
