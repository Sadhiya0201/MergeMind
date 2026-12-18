# MergeMind

**Every review teaches. Every merge gets smarter.**

MergeMind is an adaptive AI code review agent that uses Groq for code analysis and Hindsight for persistent team memory.

It retrieves relevant historical decisions, reviews code changes, presents structured findings, and learns from developer feedback to inform future reviews.

## Live Demo

Try MergeMind directly in your browser:

**Live Application:** https://mergemind-k8n2.onrender.com

**GitHub Repository:** https://github.com/Sadhiya0201/MergeMind

No local installation is required to explore the deployed demo.

## Features

- Retrieves relevant team decisions before reviewing code.
- Generates structured code review findings using Groq.
- Distinguishes team precedent from general best practices.
- Validates evidence IDs against retrieved memories.
- Records accepted and rejected developer feedback.
- Retains developer explanations in Hindsight.
- Uses previously retained feedback to influence subsequent reviews.
- Provides a web interface for submitting code diffs and reviewing findings.
- Protects review and feedback API endpoints with shared-password access.

## How It Works

1. Developer submits a code diff.
2. Hindsight retrieves relevant team memories.
3. Groq analyses the code.
4. Evidence IDs are validated.
5. Review findings are displayed.
6. Developer accepts or rejects suggestions.
7. Feedback is retained in Hindsight.
8. Future reviews can use that experience.

## Technology Stack

- Python 3.13
- FastAPI
- Uvicorn
- Groq API (`openai/gpt-oss-120b`)
- Hindsight Cloud
- hindsight-client
- python-dotenv
- Pydantic
- pytest

## Architecture

- `backend/app/main.py` — FastAPI application, API endpoints, and web interface.
- `backend/app/frontend.html` — Fluent Design-inspired frontend source.
- `backend/app/review/review_engine.py` — AI code review engine.
- `backend/app/review/feedback_engine.py` — Developer feedback processing.
- `backend/app/memory/hindsight_store.py` — Hindsight memory integration.
- `backend/tests/` — Automated tests.
- `poc/` — Proof-of-concept memory demonstration.

## Local Setup

Clone the repository:

```powershell
git clone https://github.com/Sadhiya0201/MergeMind.git
cd MergeMind
```

Create and activate a virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Create a `.env` file in the project root with your own credentials:

```env
GROQ_API_KEY=your_groq_api_key
HINDSIGHT_API_KEY=your_hindsight_api_key
HINDSIGHT_BASE_URL=your_hindsight_base_url
HINDSIGHT_BANK_ID=mergemind-team
```

Never publish API keys. Do not commit `.env` to GitHub.

## Run the Application

Start the FastAPI application:

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open the application:

http://127.0.0.1:8000

The application opens directly.

## API Endpoints

| Endpoint | Purpose | Access |
|---|---|---|
| `GET /api/health` | Service health check | Public |
| `POST /api/review` | Submit a code diff for review | Public |
| `POST /api/feedback` | Submit developer feedback | Public |

The review and feedback API endpoints are publicly accessible for hackathon evaluation.

## Deployment

MergeMind can be deployed as a Python Web Service on Render.

Configuration:

- Runtime: Python 3
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`

Configure the following environment variables in the hosting provider:

- `GROQ_API_KEY`
- `HINDSIGHT_API_KEY`
- `HINDSIGHT_BASE_URL`
- `HINDSIGHT_BANK_ID`

Keep API credentials private. The demo is publicly accessible for hackathon evaluation.

## Testing

Run the automated test suite:

```powershell
python -m pytest -q
```

The current automated test suite has passed four tests. Integration checks have also been performed with Groq and Hindsight.

## Current Limitations

- Automated GitHub pull-request integration is not implemented.
- Automatic code modification and merging are not implemented.
- Access protection currently uses a shared password, not individual user accounts.
- Rate limiting and individual usage controls are not yet implemented.
- Evidence validation checks evidence identity, not full semantic correctness.
- Feedback-driven improvement has been demonstrated through an example workflow; a controlled benchmark of learning effectiveness remains future work.

## Project Goal

Turn code review history into reusable team knowledge, helping teams make more consistent and context-aware code review decisions.

**Every review teaches. Every merge gets smarter.**