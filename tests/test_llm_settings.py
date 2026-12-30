from unittest.mock import MagicMock, patch
import httpx
import pytest

from app.services.llm_client import LLMConfigurationError, LLMProviderError, llm_client


@pytest.fixture(autouse=True)
def restore_llm_client_state():
    """Preserve and restore global llm_client runtime state around each test."""
    orig = (
        llm_client.provider,
        llm_client.model,
        llm_client.base_url,
        llm_client.anthropic_key,
        llm_client.openai_key,
    )
    yield
    (
        llm_client.provider,
        llm_client.model,
        llm_client.base_url,
        llm_client.anthropic_key,
        llm_client.openai_key,
    ) = orig


def test_ollama_configuration_and_mocked_generation():
    cfg = llm_client.configure(provider="ollama", model="llama3.2", base_url="http://localhost:11434/v1")
    assert cfg["provider"] == "ollama"
    assert cfg["is_local"] is True
    assert cfg["is_configured"] is True
    assert cfg["base_url"] == "http://localhost:11434/v1"

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "Tailored resume output from local Ollama."}}]
    }

    with patch("app.services.llm_client.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.return_value = mock_resp
        output = llm_client.generate(prompt="Tailor this resume", system_prompt="Be factual.")
        assert "Tailored resume output from local Ollama." in output


def test_ollama_connection_refused_raises_clean_provider_error():
    llm_client.configure(provider="ollama", model="llama3.2", base_url="http://localhost:11434/v1")

    with patch("app.services.llm_client.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.post.side_effect = httpx.ConnectError("refused")
        with pytest.raises(LLMProviderError, match="Could not connect to local ollama"):
            llm_client.generate(prompt="Hello")


def test_settings_llm_endpoints_and_secret_masking(client):
    # 1. GET returns safe config
    get_resp = client.get("/api/v1/settings/llm")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert "provider" in data
    assert "supported_providers" in data
    assert "ollama" in data["supported_providers"]
    assert "lmstudio" in data["supported_providers"]

    # 2. POST updates to Anthropic with key, MUST NOT echo raw key back
    secret_key = "sk-ant-test-secret-never-echo-12345"
    upd_resp = client.post(
        "/api/v1/settings/llm",
        json={"provider": "anthropic", "model": "claude-3-haiku-20240307", "api_key": secret_key},
    )
    assert upd_resp.status_code == 200
    assert secret_key not in upd_resp.text
    assert upd_resp.json()["has_anthropic_key"] is True

    # 3. POST rejects invalid provider and invalid base URL
    bad_prov = client.post("/api/v1/settings/llm", json={"provider": "invalid_provider"})
    assert bad_prov.status_code == 400

    bad_url = client.post(
        "/api/v1/settings/llm",
        json={"provider": "ollama", "base_url": "ftp://malicious.local/v1"},
    )
    assert bad_url.status_code == 400

    # 4. POST /settings/llm/test discovers local Ollama models when mocked
    mock_models_resp = MagicMock()
    mock_models_resp.status_code = 200
    mock_models_resp.json.return_value = {
        "data": [{"id": "llama3.2"}, {"id": "qwen2.5:7b"}]
    }
    with patch("app.services.llm_client.httpx.Client") as mock_client_cls:
        mock_client_cls.return_value.__enter__.return_value.get.return_value = mock_models_resp
        test_resp = client.post(
            "/api/v1/settings/llm/test",
            json={"provider": "ollama", "model": "llama3.2", "base_url": "http://localhost:11434/v1"},
        )
        assert test_resp.status_code == 200
        tdata = test_resp.json()
        assert tdata["ok"] is True
        assert "llama3.2" in tdata["available_models"]
        assert "qwen2.5:7b" in tdata["available_models"]

    # 5. Offline heuristic test always succeeds
    offline_resp = client.post("/api/v1/settings/llm/test", json={"provider": "none"})
    assert offline_resp.status_code == 200
    assert offline_resp.json()["ok"] is True
