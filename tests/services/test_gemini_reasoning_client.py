from unittest.mock import MagicMock, patch

import pytest

from reborn.services.gemini_reasoning_client import GeminiConfig, GeminiReasoningClient

FAKE_KEY = "fake-key-for-tests"  # never a real key; never logged or asserted in output


# --- GeminiConfig ------------------------------------------------------

def test_config_raises_when_no_api_key_available(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError):
        GeminiConfig()


def test_config_reads_api_key_from_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    config = GeminiConfig()
    assert config.api_key == FAKE_KEY


def test_config_explicit_api_key_overrides_environment(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    config = GeminiConfig(api_key="explicit-key")
    assert config.api_key == "explicit-key"


def test_config_defaults():
    config = GeminiConfig(api_key=FAKE_KEY)
    assert config.model == "gemini-2.5-flash"
    assert config.max_output_tokens == 1024


# --- GeminiReasoningClient ----------------------------------------------

def _fake_response(text: str):
    response = MagicMock()
    response.text = text
    return response


def test_complete_sends_text_only_when_no_image():
    config = GeminiConfig(api_key=FAKE_KEY)
    with patch("reborn.services.gemini_reasoning_client.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = _fake_response('{"completed": true}')
        mock_client_cls.return_value = mock_client

        client = GeminiReasoningClient(config)
        result = client.complete("Is the goal done?")

    assert result == '{"completed": true}'
    _, kwargs = mock_client.models.generate_content.call_args
    assert kwargs["contents"] == ["Is the goal done?"]


def test_complete_includes_image_part_when_provided():
    config = GeminiConfig(api_key=FAKE_KEY)
    with patch("reborn.services.gemini_reasoning_client.genai.Client") as mock_client_cls, \
         patch("reborn.services.gemini_reasoning_client.types.Part.from_bytes") as mock_from_bytes:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = _fake_response(
            '{"action": "WAIT", "seconds": 1}'
        )
        mock_client_cls.return_value = mock_client
        mock_from_bytes.return_value = "IMAGE_PART_SENTINEL"

        client = GeminiReasoningClient(config)
        result = client.complete("Plan the next step", image_bytes=b"fake-png-bytes")

    assert result == '{"action": "WAIT", "seconds": 1}'
    mock_from_bytes.assert_called_once_with(data=b"fake-png-bytes", mime_type="image/png")
    _, kwargs = mock_client.models.generate_content.call_args
    assert kwargs["contents"] == ["Plan the next step", "IMAGE_PART_SENTINEL"]


def test_complete_requests_json_mime_type():
    config = GeminiConfig(api_key=FAKE_KEY)
    with patch("reborn.services.gemini_reasoning_client.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = _fake_response("{}")
        mock_client_cls.return_value = mock_client

        GeminiReasoningClient(config).complete("test")

    _, kwargs = mock_client.models.generate_content.call_args
    assert kwargs["config"].response_mime_type == "application/json"


def test_complete_uses_configured_model_and_max_output_tokens():
    config = GeminiConfig(api_key=FAKE_KEY, model="gemini-2.5-flash-lite", max_output_tokens=512)
    with patch("reborn.services.gemini_reasoning_client.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = _fake_response("{}")
        mock_client_cls.return_value = mock_client

        GeminiReasoningClient(config).complete("test")

    _, kwargs = mock_client.models.generate_content.call_args
    assert kwargs["model"] == "gemini-2.5-flash-lite"
    assert kwargs["config"].max_output_tokens == 512


def test_complete_raises_when_response_has_no_text():
    config = GeminiConfig(api_key=FAKE_KEY)
    with patch("reborn.services.gemini_reasoning_client.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = _fake_response(None)
        mock_client_cls.return_value = mock_client

        with pytest.raises(RuntimeError):
            GeminiReasoningClient(config).complete("test")
