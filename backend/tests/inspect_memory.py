from backend.app.memory.hindsight_store import HindsightMemory

memory = HindsightMemory()

try:
    memory.initialize()

    result = memory.recall(
        "What did the team decide about Decimal for monetary calculations?",
        max_tokens=2048,
    )

    print("RESULT TYPE:", type(result))
    print("\nRESULT ATTRIBUTES:", vars(result))

    for index, item in enumerate(result.results):
        print(f"\n--- MEMORY {index + 1} ---")
        print("TYPE:", type(item))
        print("ATTRIBUTES:", vars(item))

finally:
    memory.close()