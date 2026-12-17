"""Hindsight smoke test for MergeMind.
All review data below is SYNTHETIC. It exists only to test the API.
"""
import os
import time
from dotenv import load_dotenv
from hindsight_client import Hindsight

load_dotenv()
BANK = "mergemind-smoke-test"

client = Hindsight(
    base_url=os.environ["HINDSIGHT_BASE_URL"],
    api_key=os.environ["HINDSIGHT_API_KEY"],
    timeout=60.0,
)

def show(title, results):
    print(f"\n--- {title} ---")
    for r in results.results:
        print(f"[{getattr(r, 'type', '?')}] {r.text}")
    if not results.results:
        print("(no results)")

# 1. Create the bank (may already exist on re-run)
try:
    client.create_bank(
        bank_id=BANK,
        name="MergeMind smoke test",
        mission="Remember a software team's code review decisions: conventions, accepted suggestions and rejected suggestions, with the reasons given.",
    )
    print("Bank created.")
except Exception as e:
    print(f"create_bank note (may already exist): {e}")

# 2. Retain synthetic historical review experiences
samples = [
    ("SYNTHETIC-pr-101-thread-1",
     "In PR 101, reviewer maya asked to use Decimal instead of float for money amounts in billing.py. The author agreed and changed it."),
    ("SYNTHETIC-pr-114-thread-2",
     "In PR 114, reviewer ravi asked to add type hints to all new public functions in services/. The author accepted."),
    ("SYNTHETIC-pr-120-thread-3",
     "In PR 120, reviewer maya asked to avoid bare except clauses and catch specific exceptions. The author agreed."),
]
for doc_id, text in samples:
    t0 = time.perf_counter()
    client.retain(
        bank_id=BANK,
        content=text,
        context="synthetic code review thread for smoke test",
        document_id=doc_id,
    )
    print(f"Retained {doc_id} in {time.perf_counter() - t0:.1f}s")

# 3. Recall
show("Recall: money handling",
     client.recall(bank_id=BANK, query="How does this team want money amounts handled in code?"))

# 4. Feedback-based learning: retain a rejection, then recall it
client.retain(
    bank_id=BANK,
    content=("The AI reviewer suggested wrapping calls in services/sync.py in try/except. "
             "The developer REJECTED it: this team lets errors propagate to the global error handler there."),
    context="developer feedback: rejected suggestion (synthetic)",
    document_id="SYNTHETIC-decision-1",
)
show("Recall: should I suggest try/except in services/sync.py?",
     client.recall(bank_id=BANK, query="Should I suggest wrapping calls in try/except in services/sync.py?"))

# 5. Reflect
answer = client.reflect(
    bank_id=BANK,
    query="What are this team's error handling conventions?",
    budget="low",
)
print("\n--- Reflect ---")
print(answer.text)
client.close()
print("\nHindsight client closed successfully.")