from typing import List, Optional
from pydantic import BaseModel, Field


class LLMSettingsResponse(BaseModel):
    provider: str
    model: str
    base_url: Optional[str] = None
    is_configured: bool
    is_local: bool
    has_anthropic_key: bool
    has_openai_key: bool
    supported_providers: List[str] = Field(default_factory=list)


class LLMSettingsUpdateRequest(BaseModel):
    provider: str = Field(..., description="One of: none, ollama, lmstudio, anthropic, openai")
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None


class LLMConnectionTestRequest(BaseModel):
    provider: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None


class LLMConnectionTestResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    base_url: Optional[str] = None
    latency_ms: float = 0.0
    available_models: List[str] = Field(default_factory=list)
    message: str
