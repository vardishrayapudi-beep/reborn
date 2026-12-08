"""NVIDIA hosted Nemotron text reasoning; no additional SDK required."""
import json
import os
import urllib.request


class NemotronReasoningClient:
    def __init__(self, api_key=None, model=None):
        self.key = api_key or os.environ.get("NVIDIA_API_KEY")
        if not self.key:
            raise ValueError("NVIDIA_API_KEY is required")
        self.model = model or os.environ.get("REBORN_NVIDIA_MODEL", "nvidia/nemotron-3.5-bolt-e4b")

    def complete(self, prompt, image_bytes=None):
        if image_bytes is not None:
            raise ValueError("This adapter only accepts text")
        payload = {"model": self.model, "messages": [{"role":"user","content":prompt}],
                   "temperature": 0.2, "max_tokens": 2048, "stream": False}
        request = urllib.request.Request("https://integrate.api.nvidia.com/v1/chat/completions",
                    data=json.dumps(payload).encode(), headers={"Authorization":"Bearer "+self.key,
                    "Content-Type":"application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.load(response)
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Empty model response")
        return content
