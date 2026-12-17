# MergeMind

**Every review teaches. Every merge gets smarter.**

MergeMind is an AI-powered code review prototype that combines Groq with Hindsight persistent team memory.

## Features

- Retrieves relevant team decisions before reviewing code.
- Generates structured code review findings using Groq.
- Distinguishes team precedent from general best practices.
- Validates evidence IDs against retrieved memories.
- Stores accepted and rejected developer feedback.
- Recalls previous decisions to reflect team conventions.

## Architecture

Developer code diff → Hindsight recall → Groq review → Evidence validation → Developer feedback → Hindsight retention.

## Technology

- Python 3.13
- Groq API (`openai/gpt-oss-120b`)
- Hindsight Cloud
- hindsight-client
- python-dotenv
- pytest

## Setup

```powershell
git clone https://github.com/Sadhiya0201/MergeMind.git
cd MergeMind
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create a `.env` file with your own API credentials. Never publish API keys or commit `.env`.

## Run Tests

```powershell
python -m pytest backend\tests\test_evidence.py -v
python -m backend.tests.test_review_engine
python -m backend.tests.test_memory
python -m backend.tests.test_feedback
python -m backend.tests.test_feedback_recall
python -m poc.smoke_test
```

The evidence-validation suite passed all four tests. Additional integration scripts were manually executed with Groq and Hindsight.

## Current Limitations

- This is currently a Python backend prototype.
- No web frontend is implemented.
- Automated GitHub pull-request integration is not implemented.
- Evidence validation checks identity, not full semantic correctness.
- A controlled before-and-after benchmark of learning from newly retained feedback remains future work.

## Project Goal

Turn code review history into reusable team knowledge.

**Every review teaches. Every merge gets smarter.**