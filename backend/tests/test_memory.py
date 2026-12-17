
from backend.app.memory.hindsight_store import HindsightMemory


memory = HindsightMemory()

try:
    # 1. Initialize the MergeMind team memory bank
    memory.initialize()
    print("MergeMind team memory bank initialized.")

    # 2. Store one synthetic review decision
    memory.remember(
        content=(
            "SYNTHETIC TEST: In PR 205, the reviewer requested "
            "input validation for public API functions. "
            "The developer accepted the suggestion."
        ),
        document_id="SYNTHETIC-mergemind-memory-check-001",
        context="Synthetic test of MergeMind memory storage.",
        tags=["synthetic", "code-review", "accepted"],
    )

    print("Synthetic review decision stored.")

    # 3. Retrieve the stored decision
    result = memory.recall(
        "What did the team decide about input validation "
        "in public API functions?"
    )

    print("\n--- Retrieved team memories ---")

    results = getattr(result, "results", [])

    if results:
        for item in results:
            print(f"[{getattr(item, 'type', 'memory')}] {item.text}")
    else:
        print("No memories returned yet.")

finally:
    memory.close()
    print("\nHindsight connection closed.")
