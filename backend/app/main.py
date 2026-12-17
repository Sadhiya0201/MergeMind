import logging
import os
import secrets
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from backend.app.review.review_engine import MergeMindReviewEngine
from backend.app.review.feedback_engine import MergeMindFeedback

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mergemind")

app = FastAPI(
    title="MergeMind",
    description="AI code review with persistent team memory",
    version="1.0.0",
)


def verify_access_password(
    x_mergemind_password: str | None = Header(default=None),
):
    configured_password = os.getenv("MERGEMIND_ACCESS_PASSWORD")

    if not configured_password:
        raise HTTPException(
            status_code=503,
            detail="Service access is not configured.",
        )

    if (
        not x_mergemind_password
        or not secrets.compare_digest(
            x_mergemind_password,
            configured_password,
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid access password.",
        )


class ReviewRequest(BaseModel):
    diff: str = Field(min_length=1, max_length=20000)
    filename: str = Field(default="unknown", max_length=255)
    context: str = Field(default="", max_length=2000)


class FeedbackRequest(BaseModel):
    finding_title: str = Field(min_length=1, max_length=500)
    finding_problem: str = Field(min_length=1, max_length=3000)
    recommendation: str = Field(min_length=1, max_length=3000)
    decision: Literal["accepted", "rejected"]
    explanation: str = Field(min_length=1, max_length=2000)
    document_id: str = Field(min_length=1, max_length=100)
    filename: str = Field(default="unknown", max_length=255)


@app.get("/api/health")
def health():
    return {"status": "healthy", "application": "MergeMind"}


@app.post("/api/review", dependencies=[Depends(verify_access_password)])
def review_code(request: ReviewRequest):
    engine = None

    try:
        engine = MergeMindReviewEngine()
        result = engine.review_diff(
            diff=request.diff,
            filename=request.filename,
            context=request.context,
        )

        return {
            "document_id": str(uuid.uuid4()),
            "summary": result.get("summary", "Review completed."),
            "findings": result["findings"],
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        logger.exception("Code review failed")
        raise HTTPException(
            status_code=502,
            detail="The review could not be completed. Check service configuration and try again.",
        ) from error
    finally:
        if engine is not None:
            try:
                engine.close()
            except Exception:
                logger.exception("Could not close review engine")


@app.post("/api/feedback", dependencies=[Depends(verify_access_password)])
def submit_feedback(request: FeedbackRequest):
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

        return {
            "status": "saved",
            "message": "Developer feedback stored in team memory.",
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        logger.exception("Feedback storage failed")
        raise HTTPException(
            status_code=502,
            detail="Feedback could not be stored. Please try again.",
        ) from error
    finally:
        if feedback is not None:
            try:
                feedback.close()
            except Exception:
                logger.exception("Could not close feedback connection")


HTML_PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>MergeMind | Intelligent Code Review</title>
<style>
:root {
  --blue:#1769aa; --blue-dark:#10558e; --blue-soft:#eaf3fb;
  --bg:#f5f7fa; --surface:#fff; --text:#202b3c;
  --muted:#68778a; --border:#e3e8ef; --green:#16834a;
  --red:#c43d42; --shadow:0 2px 8px rgba(30,50,75,.05);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:"Segoe UI",Arial,sans-serif}
button,input,textarea{font:inherit}
button{cursor:pointer}
.app{display:flex;min-height:100vh}
.sidebar{width:250px;background:#fff;border-right:1px solid var(--border);padding:23px 15px;display:flex;flex-direction:column;flex-shrink:0}
.brand{display:flex;align-items:center;gap:11px;padding:0 10px 30px}
.brand-icon{width:39px;height:39px;background:var(--blue);color:white;border-radius:10px;display:grid;place-items:center;font-size:21px;font-weight:700}
.brand-name{font-size:19px;font-weight:700;letter-spacing:-.4px}
.brand-sub{font-size:11px;color:var(--muted);margin-top:3px}
.nav-label{font-size:10px;font-weight:700;letter-spacing:1.1px;color:#8995a5;padding:12px 12px 8px}
.nav-button{width:100%;border:0;background:transparent;color:#536276;text-align:left;padding:11px 12px;border-radius:7px;display:flex;align-items:center;gap:12px;font-size:13px;margin:2px 0}
.nav-button:hover{background:#f4f7fa}
.nav-button.active{background:var(--blue-soft);color:var(--blue);font-weight:600}
.nav-icon{width:19px;text-align:center;font-size:16px}
.sidebar-bottom{margin-top:auto;border-top:1px solid var(--border);padding:17px 10px 0}
.memory-status{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
.dot{width:8px;height:8px;background:#20a464;border-radius:50%}
.main{flex:1;min-width:0}
.topbar{height:65px;background:#fff;border-bottom:1px solid var(--border);display:flex;align-items:center;justify-content:space-between;padding:0 34px}
.breadcrumb{font-size:13px;color:var(--muted)}
.avatar{width:34px;height:34px;background:#e5eff9;color:var(--blue);border-radius:50%;display:grid;place-items:center;font-size:12px;font-weight:700}
.content{max-width:1160px;margin:0 auto;padding:35px 34px 60px}
.page-heading{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:26px}
.eyebrow{font-size:11px;color:var(--blue);font-weight:700;letter-spacing:1px;text-transform:uppercase}
h1{font-size:27px;letter-spacing:-.7px;margin:7px 0}
.subtitle{font-size:13px;color:var(--muted);line-height:1.6}
.primary{border:0;background:var(--blue);color:white;padding:11px 17px;border-radius:6px;font-size:13px;font-weight:600}
.primary:hover{background:var(--blue-dark)}
.primary:disabled{opacity:.55;cursor:wait}
.secondary{border:1px solid var(--border);background:#fff;color:var(--text);padding:9px 14px;border-radius:6px;font-size:12px}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin:24px 0}
.stat-card,.panel,.finding{background:var(--surface);border:1px solid var(--border);border-radius:9px;box-shadow:var(--shadow)}
.stat-card{padding:19px}
.stat-label{font-size:12px;color:var(--muted)}
.stat-value{font-size:25px;font-weight:650;margin-top:10px}
.stat-note{font-size:11px;color:var(--muted);margin-top:5px}
.panel{padding:23px;margin-bottom:18px}
.panel-heading{font-size:16px;font-weight:650;margin:0 0 7px}
.panel-description{font-size:12px;color:var(--muted);line-height:1.6;margin:0 0 20px}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:0 17px}
.field{margin-bottom:17px}
.field.full{grid-column:1/-1}
label{display:block;font-size:12px;font-weight:600;margin-bottom:8px;color:#354357}
input,textarea{width:100%;border:1px solid #d6dee8;background:#fff;border-radius:6px;padding:11px 12px;color:var(--text);font-size:13px;outline:none}
input:focus,textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(23,105,170,.1)}
textarea{min-height:220px;resize:vertical;font-family:Consolas,monospace;line-height:1.6;background:#fbfcfe}
.form-actions{display:flex;align-items:center;gap:12px}
.status{font-size:12px;color:var(--muted);white-space:pre-wrap;margin-top:15px}
.status:empty{display:none}
.findings-heading{font-size:17px;margin:26px 0 14px}
.finding{padding:21px;margin-bottom:14px}
.finding-top{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
.severity{font-size:10px;font-weight:700;letter-spacing:.5px;padding:5px 8px;border-radius:4px;background:#fff2db;color:#946000}
.finding h3{font-size:16px;margin:13px 0 7px}
.file-name{font-size:11px;color:var(--muted)}
.finding p{font-size:13px;line-height:1.65}
.recommendation{background:#f5f8fc;border-left:3px solid var(--blue);padding:12px 14px;border-radius:0 5px 5px 0;margin-top:13px;font-size:12px;line-height:1.6}
.tag{display:inline-block;background:#eef2f7;color:#566579;padding:5px 8px;border-radius:4px;font-size:10px;margin-top:10px}
.evidence{background:#f0f7fd;border:1px solid #dcebf8;padding:11px 13px;margin-top:12px;border-radius:6px;font-size:12px;line-height:1.6;color:#365c7c}
.feedback{border-top:1px solid var(--border);margin-top:18px;padding-top:15px}
.feedback-title{font-size:12px;font-weight:600;margin-bottom:10px}
.feedback input{margin-bottom:10px}
.feedback-actions{display:flex;gap:8px}
.accept{background:#e8f5ed;color:#187344;border:1px solid #c8e8d4;border-radius:5px;padding:8px 13px;font-size:12px;font-weight:600}
.reject{background:#fff0ef;color:#b33236;border:1px solid #f2d1d0;border-radius:5px;padding:8px 13px;font-size:12px;font-weight:600}
.feedback-message{font-size:12px;color:var(--green);margin-top:10px}
.empty{padding:28px;text-align:center;color:var(--muted);font-size:13px}
.placeholder{background:#fff;border:1px solid var(--border);border-radius:9px;padding:35px;text-align:center}
.placeholder-icon{font-size:30px;margin-bottom:12px}
.footer{text-align:center;color:#8995a5;font-size:11px;padding:24px}
.view{display:none}.view.active{display:block}
@media(max-width:760px){
 .sidebar{width:65px;padding:17px 7px}
 .brand{padding:0 5px 25px}.brand-name,.brand-sub,.nav-label,.nav-text,.sidebar-bottom{display:none}
 .nav-button{justify-content:center;padding:12px 5px}
 .topbar{padding:0 16px}.content{padding:24px 15px}
 .stats{grid-template-columns:1fr}.form-grid{grid-template-columns:1fr}
 .field.full{grid-column:auto}.page-heading{align-items:flex-start;flex-direction:column}
}
</style>
</head>
<body>
<div class="app">
<aside class="sidebar">
  <div class="brand">
    <div class="brand-icon">M</div>
    <div><div class="brand-name">MergeMind</div><div class="brand-sub">Intelligent code review</div></div>
  </div>
  <div class="nav-label">WORKSPACE</div>
  <button class="nav-button active" data-view="dashboard"><span class="nav-icon">▦</span><span class="nav-text">Dashboard</span></button>
  <button class="nav-button" data-view="review"><span class="nav-icon">⌘</span><span class="nav-text">Code review</span></button>
  <div class="nav-label">INTELLIGENCE</div>
  <button class="nav-button" data-view="memory"><span class="nav-icon">◈</span><span class="nav-text">Team memory</span></button>
  <button class="nav-button" data-view="history"><span class="nav-icon">◷</span><span class="nav-text">Review history</span></button>
  <div class="nav-label">PREFERENCES</div>
  <button class="nav-button" data-view="settings"><span class="nav-icon">⚙</span><span class="nav-text">Settings</span></button>
  <div class="sidebar-bottom"><div class="memory-status"><span class="dot"></span> Hindsight integration configured</div></div>
</aside>

<div class="main">
<header class="topbar">
  <div class="breadcrumb">MergeMind <span style="color:#b0bac7"> / </span> <span id="breadcrumb">Dashboard</span></div>
  <div class="avatar">MM</div>
</header>

<div class="content">
<section class="view active" id="view-dashboard">
  <div class="page-heading">
    <div><div class="eyebrow">YOUR WORKSPACE</div><h1>Welcome to MergeMind</h1><div class="subtitle">Every review teaches. Every merge gets smarter.</div></div>
    <button class="primary" onclick="showView('review')">＋ New code review</button>
  </div>
  <div class="stats">
    <div class="stat-card"><div class="stat-label">Reviews this session</div><div class="stat-value" id="reviewCount">0</div><div class="stat-note">Reviews completed in this browser session</div></div>
    <div class="stat-card"><div class="stat-label">Findings generated</div><div class="stat-value" id="findingCount">0</div><div class="stat-note">Findings returned by the review engine</div></div>
    <div class="stat-card"><div class="stat-label">Feedback submitted</div><div class="stat-value" id="feedbackCount">0</div><div class="stat-note">Developer decisions saved this session</div></div>
  </div>
  <div class="panel">
    <h2 class="panel-heading">Start a code review</h2>
    <p class="panel-description">Submit a code diff to receive AI-powered findings informed by relevant team memories.</p>
    <button class="primary" onclick="showView('review')">Open review workspace</button>
  </div>
  <div class="panel">
    <h2 class="panel-heading">How MergeMind works</h2>
    <p class="panel-description">Groq analyzes code changes. Hindsight retrieves relevant team experiences. Developer feedback is retained to inform future reviews.</p>
    <div style="display:flex;gap:12px;flex-wrap:wrap">
      <span class="tag">01 · Retrieve memory</span><span class="tag">02 · Review code</span><span class="tag">03 · Learn from feedback</span>
    </div>
  </div>
</section>

<section class="view" id="view-review">
  <div class="page-heading"><div><div class="eyebrow">DEVELOPMENT WORKSPACE</div><h1>Code review</h1><div class="subtitle">Analyze a code change with your team's previous review experiences.</div></div></div>
  <div class="panel">
    <h2 class="panel-heading">Review your changes</h2>
    <p class="panel-description">Provide the filename, optional context and code diff below.</p>
    <div class="form-grid">
      <div class="field"><label for="filename">Filename</label><input id="filename" value="example.py"></div>
      <div class="field"><label for="context">Additional context (optional)</label><input id="context" placeholder="What does this change do?"></div>
      <div class="field full"><label for="diff">Code diff</label><textarea id="diff" placeholder="Paste your code diff here..."></textarea></div>
    </div>
    <div class="form-actions"><button class="primary" id="reviewButton" onclick="runReview()">Review code →</button><button class="secondary" onclick="clearReview()">Clear</button></div>
    <div id="status" class="status" role="status"></div>
  </div>
  <section id="results" aria-live="polite"></section>
</section>

<section class="view" id="view-memory">
  <div class="page-heading"><div><div class="eyebrow">INTELLIGENCE</div><h1>Team memory</h1><div class="subtitle">Shared experiences that help guide future code reviews.</div></div></div>
  <div class="placeholder"><div class="placeholder-icon">◈</div><h2>Memory explorer is not connected yet</h2><p class="subtitle">Hindsight memory retrieval and feedback are active in the review workflow. A browsable memory explorer requires an additional backend endpoint.</p></div>
</section>

<section class="view" id="view-history">
  <div class="page-heading"><div><div class="eyebrow">ACTIVITY</div><h1>Review history</h1><div class="subtitle">A place for past code review sessions.</div></div></div>
  <div class="placeholder"><div class="placeholder-icon">◷</div><h2>Review history is not connected yet</h2><p class="subtitle">The current backend does not expose a persistent review-history endpoint. This section will be connected when that feature is implemented.</p></div>
</section>

<section class="view" id="view-settings">
  <div class="page-heading"><div><div class="eyebrow">PREFERENCES</div><h1>Settings</h1><div class="subtitle">Current application configuration.</div></div></div>
  <div class="panel"><h2 class="panel-heading">AI review services</h2><p class="panel-description">Review generation: Groq API<br>Team memory: Hindsight<br>Feedback: Developer accept/reject decisions with explanations</p><span class="tag">Configured in local environment</span></div>
</section>
</div>
<footer class="footer">MergeMind · AI code review powered by Groq and Hindsight</footer>
</div>
</div>

<script>
let currentDocumentId = "";
let currentFilename = "";
let reviewCount = 0;
let findingCount = 0;
let feedbackCount = 0;

function showView(name) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  document.querySelectorAll(".nav-button").forEach(b => b.classList.toggle("active", b.dataset.view === name));
  const target = document.getElementById("view-" + name);
  if (target) target.classList.add("active");
  const labels = {dashboard:"Dashboard",review:"Code review",memory:"Team memory",history:"Review history",settings:"Settings"};
  document.getElementById("breadcrumb").textContent = labels[name] || "Dashboard";
}

document.querySelectorAll(".nav-button").forEach(button => {
  button.addEventListener("click", () => showView(button.dataset.view));
});

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function updateStats() {
  document.getElementById("reviewCount").textContent = reviewCount;
  document.getElementById("findingCount").textContent = findingCount;
  document.getElementById("feedbackCount").textContent = feedbackCount;
}

function getAccessPassword() {
  let password = sessionStorage.getItem("mergemind_access_password");
  if (!password) {
    password = window.prompt("Enter your MergeMind access password:");
    if (!password) throw new Error("Access password is required.");
    sessionStorage.setItem("mergemind_access_password", password);
  }
  return password;
}

function clearReview() {
  document.getElementById("filename").value = "example.py";
  document.getElementById("context").value = "";
  document.getElementById("diff").value = "";
  document.getElementById("status").textContent = "";
  document.getElementById("results").replaceChildren();
}

async function runReview() {
  const button = document.getElementById("reviewButton");
  const status = document.getElementById("status");
  const results = document.getElementById("results");
  const diff = document.getElementById("diff").value.trim();

  if (!diff) {
    status.textContent = "Please paste a code diff first.";
    return;
  }

  button.disabled = true;
  results.replaceChildren();
  status.textContent = "Reviewing code and retrieving team memories...";
  currentFilename = document.getElementById("filename").value.trim() || "unknown";

  try {
    const response = await fetch("/api/review", {
      method:"POST",
      headers:{"Content-Type":"application/json","X-MergeMind-Password":getAccessPassword()},
      body:JSON.stringify({diff,filename:currentFilename,context:document.getElementById("context").value})
    });
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 401) sessionStorage.removeItem("mergemind_access_password");
      throw new Error(data.detail || "Review failed.");
    }

    currentDocumentId = data.document_id;
    reviewCount++;
    const findings = Array.isArray(data.findings) ? data.findings : [];
    findingCount += findings.length;
    updateStats();
    status.textContent = data.summary || "Review completed.";

    if (!findings.length) {
      results.appendChild(element("div","panel empty","✓  No findings were reported for this diff."));
      return;
    }

    results.appendChild(element("h2","findings-heading","Review findings (" + findings.length + ")"));

    findings.forEach(finding => {
      const card = element("article","finding");
      const top = element("div","finding-top");
      top.appendChild(element("span","severity",(finding.severity || "info").toUpperCase()));
      top.appendChild(element("span","file-name",finding.file || currentFilename));
      card.appendChild(top);
      card.appendChild(element("h3","",finding.title || "Review finding"));
      card.appendChild(element("p","",finding.problem || ""));
      const recommendation = element("div","recommendation");
      recommendation.appendChild(element("strong","", "Recommendation: "));
      recommendation.appendChild(document.createTextNode(finding.recommendation || "No recommendation provided."));
      card.appendChild(recommendation);
      card.appendChild(element("span","tag",finding.basis || "general_best_practice"));

      (finding.historical_evidence || []).forEach(item => {
        card.appendChild(element("div","evidence","Historical team evidence: " + item));
      });

      const feedback = element("div","feedback");
      feedback.appendChild(element("div","feedback-title","Was this suggestion useful? Teach your team memory."));
      const explanation = element("input","");
      explanation.placeholder = "Explain why you accepted or rejected this suggestion";
      explanation.setAttribute("aria-label","Feedback explanation");
      feedback.appendChild(explanation);

      const actions = element("div","feedback-actions");
      const accepted = element("button","accept","Accept");
      const rejected = element("button","reject","Reject");
      accepted.type = "button";
      rejected.type = "button";
      accepted.onclick = () => sendFeedback(finding,"accepted",explanation,accepted,rejected);
      rejected.onclick = () => sendFeedback(finding,"rejected",explanation,accepted,rejected);
      actions.append(accepted,rejected);
      feedback.appendChild(actions);
      card.appendChild(feedback);
      results.appendChild(card);
    });
  } catch (error) {
    status.textContent = "Error: " + error.message;
  } finally {
    button.disabled = false;
  }
}

async function sendFeedback(finding, decision, explanation, acceptButton, rejectButton) {
  const reason = explanation.value.trim();
  if (!reason) {
    alert("Please explain your decision before submitting feedback.");
    return;
  }

  acceptButton.disabled = true;
  rejectButton.disabled = true;

  try {
    const response = await fetch("/api/feedback", {
      method:"POST",
      headers:{"Content-Type":"application/json","X-MergeMind-Password":getAccessPassword()},
      body:JSON.stringify({
        finding_title:finding.title || "Review finding",
        finding_problem:finding.problem || "Not provided",
        recommendation:finding.recommendation || "Not provided",
        decision,
        explanation:reason,
        document_id:currentDocumentId,
        filename:currentFilename
      })
    });
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 401) sessionStorage.removeItem("mergemind_access_password");
      throw new Error(data.detail || "Feedback failed.");
    }

    feedbackCount++;
    updateStats();
    explanation.value = "";
    explanation.disabled = true;
    acceptButton.disabled = true;
    rejectButton.disabled = true;
    explanation.placeholder = "Feedback saved: " + decision;
    explanation.insertAdjacentElement("afterend",element("p","feedback-message",data.message || "Developer feedback stored in team memory."));
  } catch (error) {
    alert(error.message);
    acceptButton.disabled = false;
    rejectButton.disabled = false;
  }
}
</script>
</body>
</html>
"""



@app.get("/", response_class=HTMLResponse)
def home():
    return HTML_PAGE
