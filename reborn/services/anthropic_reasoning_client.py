import base64
import os

import anthropic


class AnthropicConfig:
    """
    Configuration for the Anthropic-backed ReasoningClient.

    Reads the API key from the ANTHROPIC_API_KEY environment variable
    at construction time — never hardcoded, never accepted as a
    literal default. Fails fast with a clear message if the key is
    missing, rather than letting a missing key surface as an opaque
    authentication error from inside the SDK, potentially several
    Agent cycles into a run.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "claude-sonnet-5",
        max_tokens: int = 1024,
    ) -> None:
        resolved_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not resolved_key:
            raise ValueError(
                "ANTHROPIC_API_KEY is not set. REBORN needs a valid Anthropic "
                "API key to evaluate goals and plan actions. Set it as an "
                "environment variable before running the agent."
            )
        self.api_key = resolved_key
        self.model = model
        self.max_tokens = max_tokens


class AnthropicReasoningClient:
    """
    Concrete ReasoningClient backed by the Anthropic Messages API.

    Implements the same ReasoningClient Protocol that GoalEvaluator
    and Planner already depend on — structurally, via matching method
    signature, not through inheritance. GoalEvaluator and Planner
    import nothing from this module and know nothing about Anthropic,
    the SDK, or the request/response shape; all of that is contained
    here.
    """

    def __init__(self, config: AnthropicConfig) -> None:
        self._client = anthropic.Anthropic(api_key=config.api_key)
        self._model = config.model
        self._max_tokens = config.max_tokens

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        if image_bytes is not None:
            content.insert(0, {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": base64.b64encode(image_bytes).decode("utf-8"),
                },
            })

        response = self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            messages=[{"role": "user", "content": content}],
        )

        return "".join(
            block.text for block in response.content if block.type == "text"
        )
