import base64
import json
import time
import urllib.request

IMAGE_PATH = r"C:\Users\VARDHISH\Downloads\reborn (1)\reborn\reborn-test.png"

with open(IMAGE_PATH, "rb") as f:
    image_base64 = base64.b64encode(f.read()).decode("utf-8")

payload = {
    "model": "minicpm-v",
    "prompt": """You are the goal evaluator for a desktop AI agent.

The user's goal is: Open YouTube.

Look at the provided screenshot and determine whether the goal has been completed.

Respond with ONLY valid JSON.
Do not use markdown.
Do not explain anything.

Use exactly this format:
{
  "completed": true,
  "reason": "short explanation"
}""",
    "images": [image_base64],
    "stream": False,
}

data = json.dumps(payload).encode("utf-8")

request = urllib.request.Request(
    "http://localhost:11434/api/generate",
    data=data,
    headers={"Content-Type": "application/json"},
)

print("Sending screenshot to MiniCPM-V...")
start = time.perf_counter()

with urllib.request.urlopen(request) as response:
    result = json.loads(response.read().decode("utf-8"))

elapsed = time.perf_counter() - start

print("\nMINICPM-V RESPONSE:\n")
print(result["response"])

print(f"\nTime: {elapsed:.2f} seconds")