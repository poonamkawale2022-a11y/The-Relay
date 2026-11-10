
import os
import time
from dotenv import load_dotenv
from groq import Groq

load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

MODEL = "openai/gpt-oss-20b"

start = time.perf_counter()
first_event_ms = None
first_text_ms = None
answer = []
finish_reason = None
usage = None

try:
    stream = client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": "Explain self-attention in two short sentences."
            }
        ],
        max_completion_tokens=1024,
        stream=True,
        
    )

    for chunk in stream:
        now = time.perf_counter()

        if first_event_ms is None:
            first_event_ms = (now - start) * 1000

        if chunk.choices:
            choice = chunk.choices[0]
            content = choice.delta.content

            if content:
                if first_text_ms is None:
                    first_text_ms = (now - start) * 1000

                answer.append(content)

            if choice.finish_reason:
                finish_reason = choice.finish_reason

        if chunk.usage:
            usage = chunk.usage

    total_ms = (time.perf_counter() - start) * 1000

    print("Model:", MODEL)
    print("Answer:", "".join(answer))
    print("First event (ms):", first_event_ms)
    print("First visible text (ms):", first_text_ms)
    print("Total time (ms):", round(total_ms, 2))
    print("Finish reason:", finish_reason)
    print("Usage:", usage)

except Exception as error:
    print("Request failed:", type(error).__name__, str(error))
