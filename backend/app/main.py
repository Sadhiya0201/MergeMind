import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from groq import Groq
from pydantic import BaseModel, Field

from backend.app.database import (
    claim_initial_platform_owner,
    create_workspace,
    get_review,
    get_reviews,
    get_stats,
    list_workspaces,
    save_feedback,
    save_review,
)
from backend.app.review.review_engine import MergeMindReviewEngine
from backend.app.review.feedback_engine import MergeMindFeedback
from backend.app.memory.hindsight_store import (
    HindsightMemory,
    bank_id_for_workspace,
)
from backend.app.auth import get_current_user
from backend.app.tenant_db import WorkspaceContext, get_workspace_context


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

class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)



@app.get("/api/config")
def public_config():
    """Expose only the public Supabase client configuration."""
    supabase_url = os.getenv("SUPABASE_URL")
    publishable_key = os.getenv("SUPABASE_PUBLISHABLE_KEY")

    if not supabase_url or not publishable_key:
        raise HTTPException(
            status_code=503,
            detail="Supabase frontend configuration is missing.",
        )

    return {
        "supabase_url": supabase_url,
        "supabase_publishable_key": publishable_key,
    }


@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "application": "MergeMind",
    }



def resolve_workspace(workspace: WorkspaceContext) -> tuple[dict, str]:
    """Resolve workspace role and Legacy status from PostgreSQL."""
    memberships = list_workspaces(workspace.claims)
    selected = next(
        (
            item for item in memberships
            if str(item.get("id")) == str(workspace.workspace_id)
        ),
        None,
    )

    if selected is None:
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this workspace.",
        )

    bank_id = bank_id_for_workspace(
        workspace.workspace_id,
        is_legacy=bool(selected.get("is_legacy")),
    )
    return selected, bank_id


def require_editor(workspace_metadata: dict) -> None:
    """Allow review and feedback writes only for workspace editors."""
    if workspace_metadata.get("role") not in {
        "owner", "admin", "developer"
    }:
        raise HTTPException(
            status_code=403,
            detail="A workspace editor role is required for this action.",
        )


@app.get("/api/workspaces")
def get_user_workspaces(
    claims: dict = Depends(get_current_user),
):
    """Claim the initial Legacy owner when eligible, then list memberships."""
    try:
        claimed = claim_initial_platform_owner(claims)
        memberships = list_workspaces(claims)
        return {
            "workspaces": memberships,
            "initial_owner_claimed": claimed,
        }
    except Exception as error:
        logger.exception("Could not load user workspaces")
        raise HTTPException(
            status_code=503,
            detail="Workspaces are temporarily unavailable. Verify that the tenant migration has been applied.",
        ) from error


@app.post("/api/workspaces")
def create_user_workspace(
    request: WorkspaceCreateRequest,
    claims: dict = Depends(get_current_user),
):
    """Create a workspace and explicitly provision its isolated memory bank."""
    try:
        claim_initial_platform_owner(claims)
        workspace_id = create_workspace(claims, request.name)
    except Exception as error:
        logger.exception("Could not create workspace")
        raise HTTPException(
            status_code=503,
            detail="The workspace could not be created.",
        ) from error

    bank_id = bank_id_for_workspace(workspace_id, is_legacy=False)
    memory = None
    memory_status = "provisioned"

    try:
        memory = HindsightMemory(bank_id=bank_id)
        memory.provision()
    except Exception:
        memory_status = "provision_pending"
        logger.exception(
            "Workspace was created, but its Hindsight bank needs provisioning"
        )
    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close Hindsight client")

    return {
        "workspace_id": workspace_id,
        "memory_status": memory_status,
        "message": (
            "Workspace created and its memory bank provisioned."
            if memory_status == "provisioned"
            else (
                "Workspace created. Memory provisioning is pending; "
                "retry using the workspace memory provisioning endpoint."
            )
        ),
    }


@app.post("/api/workspaces/{workspace_id}/memory/provision")
def provision_workspace_memory(
    workspace_id: str,
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    """Retry memory-bank provisioning for an authorized workspace owner/admin."""
    if str(workspace.workspace_id) != workspace_id:
        raise HTTPException(
            status_code=400,
            detail="The workspace ID in the URL and header must match.",
        )

    metadata, bank_id = resolve_workspace(workspace)

    if metadata.get("role") not in {"owner", "admin"}:
        raise HTTPException(
            status_code=403,
            detail="Only workspace owners and admins can provision memory.",
        )

    if metadata.get("is_legacy"):
        raise HTTPException(
            status_code=400,
            detail="The existing Legacy memory bank must not be recreated.",
        )

    memory = None
    try:
        memory = HindsightMemory(bank_id=bank_id)
        result = memory.provision()
        return {
            "workspace_id": workspace_id,
            "memory_status": "provisioned",
            "result": str(result),
        }
    except Exception as error:
        logger.exception("Workspace memory provisioning failed")
        raise HTTPException(
            status_code=502,
            detail="Workspace memory could not be provisioned.",
        ) from error
    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close Hindsight client")



@app.get("/api/health/database")
def database_health(
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        stats = get_stats(workspace)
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



def check_hindsight_service(bank_id: str) -> dict:
    """Verify the selected workspace bank without creating or updating it."""
    if not os.getenv("HINDSIGHT_BASE_URL") or not os.getenv("HINDSIGHT_API_KEY"):
        return {
            "status": "not_configured",
            "message": "Hindsight credentials are not configured on the server.",
        }

    memory = None
    try:
        memory = HindsightMemory(bank_id=bank_id)
        memory.initialize()
        return {
            "status": "connected",
            "message": "The selected workspace memory bank responded successfully.",
        }
    except Exception:
        logger.exception("Hindsight service health check failed")
        return {
            "status": "unavailable",
            "message": "The selected workspace memory bank is unavailable or not provisioned.",
        }
    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close Hindsight health-check client")


@app.get("/api/health/services")
def services_health(
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    """Return service status without exposing credentials or other tenants."""
    metadata, bank_id = resolve_workspace(workspace)

    try:
        get_stats(workspace)
        postgres = {
            "status": "connected",
            "message": "PostgreSQL responded successfully.",
        }
    except Exception:
        logger.exception("PostgreSQL service health check failed")
        postgres = {
            "status": "unavailable",
            "message": "PostgreSQL could not be reached.",
        }

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "workspace_id": str(workspace.workspace_id),
        "services": {
            "groq": check_groq_service(),
            "hindsight": check_hindsight_service(bank_id),
            "postgresql": postgres,
        },
    }


@app.post("/api/review")
def review_code(
    request: ReviewRequest,
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    engine = None

    try:
        metadata, bank_id = resolve_workspace(workspace)
        require_editor(metadata)

        engine = MergeMindReviewEngine(bank_id=bank_id)

        result = engine.review_diff(
            diff=request.diff,
            filename=request.filename,
            context=request.context,
            preferences=request.preferences.model_dump(),
        )

        summary = result.get("summary", "Review completed.")
        findings = result["findings"]
        document_id = str(uuid.uuid4())

        save_review(
            workspace=workspace,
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

    except HTTPException:
        raise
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
                "Check workspace memory provisioning and service configuration."
            ),
        ) from error
    finally:
        if engine is not None:
            try:
                engine.close()
            except Exception:
                logger.exception("Could not close review engine")


@app.post("/api/feedback")
def submit_feedback(
    request: FeedbackRequest,
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    metadata, bank_id = resolve_workspace(workspace)
    require_editor(metadata)

    try:
        uuid.UUID(request.document_id)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid review document ID.",
        ) from error

    try:
        feedback_id = save_feedback(
            workspace=workspace,
            document_id=request.document_id,
            filename=request.filename,
            finding_title=request.finding_title,
            finding_problem=request.finding_problem,
            recommendation=request.recommendation,
            decision=request.decision,
            explanation=request.explanation,
        )
    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail="Review not found in the active workspace.",
        ) from error
    except Exception as error:
        logger.exception("Could not save feedback in PostgreSQL")
        raise HTTPException(
            status_code=502,
            detail="Feedback could not be saved. Make sure the review exists.",
        ) from error

    # PostgreSQL is authoritative; Hindsight synchronization is best-effort.
    memory_status = "saved"
    feedback = None

    try:
        feedback = MergeMindFeedback(bank_id=bank_id)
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
            "Feedback saved to review history and workspace memory."
            if memory_status == "saved"
            else (
                "Feedback saved to review history, but workspace memory "
                "could not be updated. The database record is safe."
            )
        ),
    }


@app.get("/api/reviews")
def review_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        return get_reviews(
            workspace=workspace,
            limit=limit,
            offset=offset,
        )
    except Exception as error:
        logger.exception("Could not retrieve review history")
        raise HTTPException(
            status_code=503,
            detail="Review history is temporarily unavailable.",
        ) from error


@app.get("/api/reviews/{document_id}")
def review_detail(
    document_id: str,
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        result = get_review(workspace, document_id)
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
def dashboard_stats(
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    try:
        return get_stats(workspace)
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
    workspace: WorkspaceContext = Depends(get_workspace_context),
):
    memory = None

    try:
        metadata, bank_id = resolve_workspace(workspace)
        memory = HindsightMemory(bank_id=bank_id)

        recalled = memory.recall(q, max_tokens=2048)

        items = [
            serialize_memory_item(item)
            for item in getattr(recalled, "results", [])
        ]

        return {
            "query": q,
            "workspace_id": str(workspace.workspace_id),
            "count": len(items),
            "memories": items,
        }

    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Workspace memory retrieval failed")
        raise HTTPException(
            status_code=502,
            detail="Workspace memory could not be retrieved.",
        ) from error
    finally:
        if memory is not None:
            try:
                memory.close()
            except Exception:
                logger.exception("Could not close memory connection")

@app.get("/signup", response_class=HTMLResponse)
def signup_page():
    if not FRONTEND_FILE.is_file():
        raise HTTPException(status_code=500, detail="Frontend file not found.")
    return FRONTEND_FILE.read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
def home():
    if not FRONTEND_FILE.is_file():
        raise HTTPException(
            status_code=500,
            detail="The MergeMind frontend file could not be found.",
        )

    return FRONTEND_FILE.read_text(encoding="utf-8")
