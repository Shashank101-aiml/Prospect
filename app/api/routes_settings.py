from fastapi import APIRouter, HTTPException

from app.schemas.settings import (
    LLMConnectionTestRequest,
    LLMConnectionTestResponse,
    LLMSettingsResponse,
    LLMSettingsUpdateRequest,
)
from app.services.llm_client import LLMConfigurationError, llm_client

router = APIRouter()


@router.get("/settings/llm", response_model=LLMSettingsResponse)
async def get_llm_settings():
    """Returns active LLM provider settings without ever exposing raw API keys."""
    return LLMSettingsResponse(**llm_client.get_public_config())


@router.post("/settings/llm", response_model=LLMSettingsResponse)
async def update_llm_settings(req: LLMSettingsUpdateRequest):
    """Updates the active LLM provider, model, and optional local base URL at runtime."""
    try:
        updated = llm_client.configure(
            provider=req.provider,
            model=req.model,
            base_url=req.base_url,
            api_key=req.api_key,
        )
        return LLMSettingsResponse(**updated)
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/settings/llm/test", response_model=LLMConnectionTestResponse)
async def test_llm_connection(req: LLMConnectionTestRequest):
    """Tests connectivity to the selected local (Ollama/LM Studio) or hosted LLM provider."""
    result = llm_client.test_connection(
        provider=req.provider,
        model=req.model,
        base_url=req.base_url,
    )
    return LLMConnectionTestResponse(**result)
