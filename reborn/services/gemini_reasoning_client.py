import os

from google import genai
from google.genai import types


class GeminiConfig:
    """
    Configuration for the Gemini-backed ReasoningClient.

    Reads the API key from the GEMINI_API_KEY environment variable at
    construction time — never hardcoded, never accepted as a literal
    default. Fails fast with a clear message if the key is missing,
    same pattern as AnthropicConfig.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-2.5-flash",
        max_output_tokens: int = 1024,
    ) -> None:
        resolved_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not resolved_key:
            raise ValueError(
                "GEMINI_API_KEY is not set. REBORN needs a valid Gemini API "
                "key to evaluate goals and plan actions. Set it as an "
                "environment variable before running the agent."
            )
        self.api_key = resolved_key
        self.model = model
        self.max_output_tokens = max_output_tokens


class GeminiReasoningClient:
    """
    Concrete ReasoningClient backed by the Gemini API.

    Implements the same ReasoningClient Protocol that GoalEvaluator
    and Planner already depend on — structurally, via matching method
    signature, not through inheritance. GoalEvaluator and Planner
    import nothing from this module and know nothing about Gemini,
    the SDK, or the request/response shape; all of that is contained
    here, mirroring how AnthropicReasoningClient is isolated.
    """

    def __init__(self, config: GeminiConfig) -> None:
        self._client = genai.Client(api_key=config.api_key)
        self._model = config.model
        self._max_output_tokens = config.max_output_tokens

    def complete(self, prompt: str, image_bytes: bytes | None = None) -> str:
        contents: list = [prompt]
        if image_bytes is not None:
            contents.append(types.Part.from_bytes(data=image_bytes, mime_type="image/png"))

        response = self._client.models.generate_content(
            model=self._model,
            contents=contents,
            config=types.GenerateContentConfig(
                max_output_tokens=self._max_output_tokens,
                # Forces Gemini to return raw JSON, not JSON wrapped in a
                # markdown code fence. GoalEvaluator/Planner already ask
                # for JSON-only in their prompts; this makes the model
                # actually comply at the API level rather than relying on
                # prompt-following alone, which matters more for a free-
                # tier model than it did for Claude.
                response_mime_type="application/json",
            ),
        )

        if response.text is None:
            raise RuntimeError("Gemini returned no text content in its response")

        return response.text
