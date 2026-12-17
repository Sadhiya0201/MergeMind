
import os

from dotenv import load_dotenv
from groq import Groq


load_dotenv()

api_key = os.getenv("GROQ_API_KEY")

if not api_key:
    raise ValueError("GROQ_API_KEY is missing from .env")

client = Groq(api_key=api_key)

print("Connecting to Groq...")

response = client.chat.completions.create(
    model="openai/gpt-oss-120b",
    messages=[
        {
            "role": "system",
            "content": "You are MergeMind, an AI code review assistant."
        },
        {
            "role": "user",
            "content": (
                "Reply in one sentence: "
                "What is one important benefit of validating API input?"
            )
        }
    ],
    max_completion_tokens=256,
)

print("\n--- Groq response ---")
print(response.choices[0].message.content)

print("\nGroq connection test successful!")

client.close()
