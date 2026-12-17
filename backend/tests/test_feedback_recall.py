
from backend.app.memory.hindsight_store import HindsightMemory


memory = HindsightMemory()
memory.initialize()

try:
    # Test accepted feedback retrieval
    queries = [
        "What did the team decide about using Decimal for money calculations?",
        "Why does the team reject unnecessary try except blocks in services/sync.py?",
    ]

    for query in queries:
        print("\n" + "=" * 60)
        print("QUESTION:", query)
        print("=" * 60)

        result = memory.recall(query, max_tokens=2048)

        if result.results:
            for item in result.results:
                print(f"\n[{item.type}]")
                print(item.text)
        else:
            print("No relevant memories retrieved.")

finally:
    memory.close()
    print("\nHindsight connection closed.")
