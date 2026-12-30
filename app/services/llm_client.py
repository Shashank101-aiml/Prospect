import logging
import time
from typing import Any, Dict, List, Optional, TypeVar
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger("prospect.llm")

T = TypeVar("T", bound=BaseModel)

SUPPORTED_PROVIDERS = {"none", "ollama", "lmstudio", "anthropic", "openai"}
LOCAL_PROVIDERS = {"ollama", "lmstudio"}

DEFAULT_BASE_URLS = {
    "ollama": "http://localhost:11434/v1",
    "lmstudio": "http://localhost:1234/v1",
}

DEFAULT_MODELS = {
    "none": "heuristic-offline",
    "ollama": "llama3.2",
    "lmstudio": "local-model",
    "anthropic": "claude-3-haiku-20240307",
    "openai": "gpt-4o-mini",
}


class LLMConfigurationError(Exception):
    """Raised when LLM is requested but required API keys or configurations are missing."""
    pass


class LLMProviderError(Exception):
    """Raised when an external or local LLM provider encounters an error (rate limit, timeout, auth, unreachable)."""
    pass


def _validate_base_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LLMConfigurationError("LLM base_url must be a valid http:// or https:// URL.")
    return url.strip().rstrip("/")


class LLMClient:
    """
    Production LLM provider abstraction supporting:
      - Local OpenAI-compatible servers (Ollama, LM Studio) with zero API key cost
      - Hosted cloud providers (Anthropic Claude, OpenAI)
      - Offline heuristic mode ("none")
    Fails explicitly with clear actionable errors instead of silently fabricating output.
    """

    def __init__(self):
        self.provider = (settings.LLM_PROVIDER or "anthropic").lower()
        self.anthropic_key = settings.ANTHROPIC_API_KEY
        self.openai_key = settings.OPENAI_API_KEY
        self.model = settings.LLM_MODEL or DEFAULT_MODELS.get(self.provider, "claude-3-haiku-20240307")
        self.base_url = settings.LLM_BASE_URL or DEFAULT_BASE_URLS.get(self.provider)

    def _has_valid_key(self, key: Optional[str]) -> bool:
        return bool(key and key.strip() not in {"", "mock-api-key", "your-api-key"})

    def is_configured(self) -> bool:
        """Checks if the active provider is configured and ready for inference."""
        if self.provider == "none":
            return False
        if self.provider in LOCAL_PROVIDERS:
            return bool(self.base_url and self.model)
        if self.provider == "anthropic":
            return self._has_valid_key(self.anthropic_key)
        if self.provider == "openai":
            return self._has_valid_key(self.openai_key)
        return False

    def get_public_config(self) -> Dict[str, Any]:
        """Returns safe runtime configuration without exposing raw API keys."""
        return {
            "provider": self.provider,
            "model": self.model,
            "base_url": self.base_url,
            "is_configured": self.is_configured(),
            "is_local": self.provider in LOCAL_PROVIDERS,
            "has_anthropic_key": self._has_valid_key(self.anthropic_key),
            "has_openai_key": self._has_valid_key(self.openai_key),
            "supported_providers": sorted(SUPPORTED_PROVIDERS),
        }

    def configure(
        self,
        provider: str,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Updates the active LLM provider configuration at runtime in memory."""
        prov = (provider or "").strip().lower()
        if prov not in SUPPORTED_PROVIDERS:
            raise LLMConfigurationError(
                f"Unsupported LLM provider '{provider}'. Supported: {', '.join(sorted(SUPPORTED_PROVIDERS))}."
            )

        resolved_base_url: Optional[str] = None
        if base_url and base_url.strip():
            resolved_base_url = _validate_base_url(base_url)
        elif prov in DEFAULT_BASE_URLS:
            resolved_base_url = DEFAULT_BASE_URLS[prov]

        self.provider = prov
        self.base_url = resolved_base_url
        self.model = (model or "").strip() or DEFAULT_MODELS.get(prov, "claude-3-haiku-20240307")

        if api_key is not None and api_key.strip():
            if prov == "anthropic":
                self.anthropic_key = api_key.strip()
            elif prov == "openai":
                self.openai_key = api_key.strip()

        return self.get_public_config()

    def test_connection(
        self,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Probes connectivity for the active (or specified) provider.
        For Ollama / LM Studio, queries `/models` and returns discovered local models.
        """
        prov = (provider or self.provider).strip().lower()
        target_model = (model or self.model).strip()
        target_url = (base_url or self.base_url or DEFAULT_BASE_URLS.get(prov) or "").strip().rstrip("/")

        if prov == "none":
            return {
                "ok": True,
                "provider": "none",
                "model": "heuristic-offline",
                "base_url": None,
                "latency_ms": 0,
                "available_models": [],
                "message": "Offline deterministic heuristic mode is active (zero external API or local server required).",
            }

        if prov in LOCAL_PROVIDERS:
            if not target_url:
                return {
                    "ok": False,
                    "provider": prov,
                    "model": target_model,
                    "base_url": None,
                    "latency_ms": 0,
                    "available_models": [],
                    "message": f"Base URL is required for local provider '{prov}'.",
                }
            try:
                validated_url = _validate_base_url(target_url)
            except LLMConfigurationError as exc:
                return {
                    "ok": False,
                    "provider": prov,
                    "model": target_model,
                    "base_url": target_url,
                    "latency_ms": 0,
                    "available_models": [],
                    "message": str(exc),
                }

            start = time.perf_counter()
            try:
                with httpx.Client(timeout=5.0) as client:
                    resp = client.get(f"{validated_url}/models")
                latency_ms = round((time.perf_counter() - start) * 1000, 1)
                if resp.status_code != 200:
                    return {
                        "ok": False,
                        "provider": prov,
                        "model": target_model,
                        "base_url": validated_url,
                        "latency_ms": latency_ms,
                        "available_models": [],
                        "message": f"Local server at {validated_url} returned HTTP {resp.status_code}.",
                    }
                payload = resp.json()
                models: List[str] = []
                if isinstance(payload, dict) and isinstance(payload.get("data"), list):
                    models = [str(m.get("id")) for m in payload["data"] if isinstance(m, dict) and m.get("id")]
                return {
                    "ok": True,
                    "provider": prov,
                    "model": target_model,
                    "base_url": validated_url,
                    "latency_ms": latency_ms,
                    "available_models": models,
                    "message": (
                        f"Connected to {prov} at {validated_url} ({len(models)} model(s) discovered)."
                        if models
                        else f"Connected to {prov} at {validated_url}."
                    ),
                }
            except httpx.ConnectError:
                latency_ms = round((time.perf_counter() - start) * 1000, 1)
                return {
                    "ok": False,
                    "provider": prov,
                    "model": target_model,
                    "base_url": validated_url,
                    "latency_ms": latency_ms,
                    "available_models": [],
                    "message": f"Could not reach {prov} at {validated_url}. Start {prov} locally or switch to Offline Heuristic mode.",
                }
            except Exception as exc:
                latency_ms = round((time.perf_counter() - start) * 1000, 1)
                return {
                    "ok": False,
                    "provider": prov,
                    "model": target_model,
                    "base_url": validated_url,
                    "latency_ms": latency_ms,
                    "available_models": [],
                    "message": f"Connection test failed for {prov}: {str(exc)}",
                }

        # Hosted providers: verify key presence without incurring paid token usage
        if prov == "anthropic":
            configured = self._has_valid_key(self.anthropic_key)
            return {
                "ok": configured,
                "provider": prov,
                "model": target_model,
                "base_url": None,
                "latency_ms": 0,
                "available_models": [],
                "message": (
                    "Anthropic API key is configured and ready."
                    if configured
                    else "ANTHROPIC_API_KEY is missing. Add a key in Settings or .env."
                ),
            }
        if prov == "openai":
            configured = self._has_valid_key(self.openai_key)
            return {
                "ok": configured,
                "provider": prov,
                "model": target_model,
                "base_url": None,
                "latency_ms": 0,
                "available_models": [],
                "message": (
                    "OpenAI API key is configured and ready."
                    if configured
                    else "OPENAI_API_KEY is missing. Add a key in Settings or .env."
                ),
            }

        return {
            "ok": False,
            "provider": prov,
            "model": target_model,
            "base_url": target_url or None,
            "latency_ms": 0,
            "available_models": [],
            "message": f"Unsupported provider '{prov}'.",
        }

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: int = 2500,
        temperature: float = 0.2,
    ) -> str:
        """
        Executes a real text generation request to the configured LLM provider.
        Raises LLMConfigurationError if keys/configuration are missing.
        """
        if not self.is_configured():
            raise LLMConfigurationError(
                f"LLM Provider '{self.provider}' is not configured. "
                f"Configure a local provider (Ollama/LM Studio) or add an API key in Settings / .env."
            )

        if self.provider in LOCAL_PROVIDERS:
            return self._call_openai_compatible(prompt, system_prompt, max_tokens, temperature)
        if self.provider == "anthropic":
            return self._call_anthropic(prompt, system_prompt, max_tokens, temperature)
        if self.provider == "openai":
            return self._call_openai(prompt, system_prompt, max_tokens, temperature)
        raise LLMConfigurationError(
            f"Unsupported LLM provider: '{self.provider}'. Use 'ollama', 'lmstudio', 'anthropic', 'openai', or 'none'."
        )

    def _call_openai_compatible(
        self,
        prompt: str,
        system_prompt: Optional[str],
        max_tokens: int,
        temperature: float,
    ) -> str:
        """Calls any OpenAI-compatible local inference server (Ollama, LM Studio) over HTTP."""
        base = _validate_base_url(self.base_url or DEFAULT_BASE_URLS.get(self.provider, "http://localhost:11434/v1"))
        messages: List[Dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }

        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(
                    f"{base}/chat/completions",
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
            if resp.status_code != 200:
                raise LLMProviderError(
                    f"Local LLM server ({self.provider}) returned HTTP {resp.status_code}: {resp.text[:200]}"
                )
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise LLMProviderError(f"Local LLM server ({self.provider}) returned no completion choices.")
            content = (choices[0].get("message") or {}).get("content") or ""
            return content.strip()
        except httpx.ConnectError:
            raise LLMProviderError(
                f"Could not connect to local {self.provider} server at {base}. Ensure it is running."
            )
        except httpx.TimeoutException:
            raise LLMProviderError(f"Local {self.provider} request timed out after 60 seconds.")
        except LLMProviderError:
            raise
        except Exception as e:
            logger.error("Local LLM call failed: %s", str(e))
            raise LLMProviderError(f"Local LLM ({self.provider}) error: {str(e)}")

    def _call_anthropic(
        self,
        prompt: str,
        system_prompt: Optional[str],
        max_tokens: int,
        temperature: float,
    ) -> str:
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=self.anthropic_key, timeout=30.0)

            kwargs: Dict[str, Any] = {
                "model": self.model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": [{"role": "user", "content": prompt}],
            }
            if system_prompt:
                kwargs["system"] = system_prompt

            response = client.messages.create(**kwargs)
            return response.content[0].text
        except ImportError:
            raise LLMConfigurationError("The 'anthropic' package is not installed.")
        except anthropic.AuthenticationError:
            raise LLMProviderError("Anthropic authentication failed. The provided ANTHROPIC_API_KEY is invalid.")
        except anthropic.RateLimitError:
            raise LLMProviderError("Anthropic rate limit reached. Please retry after a brief delay.")
        except anthropic.APITimeoutError:
            raise LLMProviderError("Anthropic API request timed out after 30 seconds.")
        except Exception as e:
            logger.error("Anthropic API call failed: %s", str(e))
            raise LLMProviderError(f"Anthropic provider error: {str(e)}")

    def _call_openai(
        self,
        prompt: str,
        system_prompt: Optional[str],
        max_tokens: int,
        temperature: float,
    ) -> str:
        try:
            import openai
            client = openai.OpenAI(api_key=self.openai_key, timeout=30.0)

            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})

            model_name = "gpt-4o-mini" if "haiku" in self.model else self.model
            response = client.chat.completions.create(
                model=model_name,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return response.choices[0].message.content or ""
        except ImportError:
            raise LLMConfigurationError("The 'openai' package is not installed.")
        except openai.AuthenticationError:
            raise LLMProviderError("OpenAI authentication failed. The provided OPENAI_API_KEY is invalid.")
        except openai.RateLimitError:
            raise LLMProviderError("OpenAI rate limit reached. Please retry shortly.")
        except Exception as e:
            logger.error("OpenAI API call failed: %s", str(e))
            raise LLMProviderError(f"OpenAI provider error: {str(e)}")


llm_client = LLMClient()
