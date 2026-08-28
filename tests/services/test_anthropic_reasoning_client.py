from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("anthropic", reason="anthropic is an optional dependency; install with pip install -e '.[anthropic]' to run these tests")

from reborn.services.anthropic_reasoning_client import (
    AnthropicConfig,
    AnthropicReasoningClient,
)


# --- AnthropicConfig -------------------------------------------------

def test_config_raises_when_no_api_key_available(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValueError):
        AnthropicConfig()


def test_config_reads_api_key_from_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-env")
    config = AnthropicConfig()
    assert config.api_key == "sk-ant-from-env"


def test_config_explicit_api_key_overrides_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-env")
    config = AnthropicConfig(api_key="sk-ant-explicit")
    assert config.api_key == "sk-ant-explicit"


def test_config_defaults():
    config = AnthropicConfig(api_key="sk-ant-test")
    assert config.model == "claude-sonnet-5"
    assert config.max_tokens == 1024


# --- AnthropicReasoningClient -----------------------------------------

def _fake_response(text: str):
    block = MagicMock()
    block.type = "text"
    block.text = text
    response = MagicMock()
    response.content = [block]
    return response


def test_complete_sends_text_only_when_no_image():
    config = AnthropicConfig(api_key="sk-ant-test")
    with patch("reborn.services.anthropic_reasoning_client.anthropic.Anthropic") as mock_anthropic_cls:
        mock_client = MagicMock()
        mock_client.messages.create.return_value = _fake_response('{"completed": true}')
        mock_anthropic_cls.return_value = mock_client

        client = AnthropicReasoningClient(config)
        result = client.complete("Is the goal done?")

    assert result == '{"completed": true}'
    _, kwargs = mock_client.messages.create.call_args
    content = kwargs["messages"][0]["content"]
    assert len(content) == 1
    assert content[0]["type"] == "text"


def test_complete_includes_image_block_when_provided():
    config = AnthropicConfig(api_key="sk-ant-test")
    with patch("reborn.services.anthropic_reasoning_client.anthropic.Anthropic") as mock_anthropic_cls:
        mock_client = MagicMock()
        mock_client.messages.create.return_value = _fake_response('{"action": "WAIT", "seconds": 1}')
        mock_anthropic_cls.return_value = mock_client

        client = AnthropicReasoningClient(config)
        result = client.complete("Plan the next step", image_bytes=b"fake-png-bytes")

    assert result == '{"action": "WAIT", "seconds": 1}'
    _, kwargs = mock_client.messages.create.call_args
    content = kwargs["messages"][0]["content"]
    assert len(content) == 2
    assert content[0]["type"] == "image"
    assert content[0]["source"]["media_type"] == "image/png"
    assert content[1]["type"] == "text"


def test_complete_uses_configured_model_and_max_tokens():
    config = AnthropicConfig(api_key="sk-ant-test", model="claude-haiku-4-5-20251001", max_tokens=512)
    with patch("reborn.services.anthropic_reasoning_client.anthropic.Anthropic") as mock_anthropic_cls:
        mock_client = MagicMock()
        mock_client.messages.create.return_value = _fake_response("ok")
        mock_anthropic_cls.return_value = mock_client

        AnthropicReasoningClient(config).complete("test")

    _, kwargs = mock_client.messages.create.call_args
    assert kwargs["model"] == "claude-haiku-4-5-20251001"
    assert kwargs["max_tokens"] == 512
