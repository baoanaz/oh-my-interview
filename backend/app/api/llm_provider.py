from typing import Annotated

from fastapi import APIRouter, Depends

from app.ai.openai_compatible import OpenAICompatibleChatClient
from app.api.deps import get_llm_provider_service
from app.core.response import Result, success
from app.schemas.llm_provider import (
    AsrConfig,
    AsrConfigRequest,
    CreateProviderRequest,
    DefaultProvider,
    ProviderConnectivityTestRequest,
    ProviderItem,
    ProviderTestResult,
    TtsConfig,
    TtsConfigRequest,
    UpdateProviderRequest,
)
from app.services.llm_provider_service import LlmProviderService


router = APIRouter(prefix="/llm-provider", tags=["llm-provider"])
chat_client = OpenAICompatibleChatClient()
LlmProviderServiceDep = Annotated[LlmProviderService, Depends(get_llm_provider_service)]


@router.get("/list")
def list_providers(llm_provider_service: LlmProviderServiceDep) -> Result[list[ProviderItem]]:
    return success(llm_provider_service.list_providers())


@router.get("/default-provider")
def get_default_provider(llm_provider_service: LlmProviderServiceDep) -> Result[DefaultProvider]:
    return success(llm_provider_service.get_default_provider())


@router.put("/default-provider")
def update_default_provider(
    request: DefaultProvider,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.update_default_provider(request)
    return success()


@router.put("/default-embedding-provider")
def update_default_embedding_provider(
    request: DefaultProvider,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.update_default_embedding_provider(request)
    return success()


@router.get("/voice/asr")
def get_asr_config(llm_provider_service: LlmProviderServiceDep) -> Result[AsrConfig]:
    return success(llm_provider_service.get_asr_config())


@router.put("/voice/asr")
def update_asr_config(
    request: AsrConfigRequest,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.reject_voice_write()
    return success()


@router.post("/voice/asr/test")
def test_asr_config(llm_provider_service: LlmProviderServiceDep) -> Result[ProviderTestResult]:
    llm_provider_service.reject_voice_test()
    return success()


@router.get("/voice/tts")
def get_tts_config(llm_provider_service: LlmProviderServiceDep) -> Result[TtsConfig]:
    return success(llm_provider_service.get_tts_config())


@router.put("/voice/tts")
def update_tts_config(
    request: TtsConfigRequest,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.reject_voice_write()
    return success()


@router.post("/reload")
def reload_providers(llm_provider_service: LlmProviderServiceDep) -> Result[None]:
    llm_provider_service.reload_providers()
    return success()


@router.post("/test")
def test_provider_config(
    request: ProviderConnectivityTestRequest,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[ProviderTestResult]:
    return success(
        llm_provider_service.test_provider_config(request, chat_client.test_connectivity)
    )


@router.post("")
def create_provider(
    request: CreateProviderRequest,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.create_provider(request)
    return success()


@router.get("/{provider_id}")
def get_provider(provider_id: str, llm_provider_service: LlmProviderServiceDep) -> Result[ProviderItem]:
    return success(llm_provider_service.get_provider(provider_id))


@router.put("/{provider_id}")
def update_provider(
    provider_id: str,
    request: UpdateProviderRequest,
    llm_provider_service: LlmProviderServiceDep,
) -> Result[None]:
    llm_provider_service.update_provider(provider_id, request)
    return success()


@router.delete("/{provider_id}")
def delete_provider(provider_id: str, llm_provider_service: LlmProviderServiceDep) -> Result[None]:
    llm_provider_service.delete_provider(provider_id)
    return success()


@router.post("/{provider_id}/test")
def test_provider(provider_id: str, llm_provider_service: LlmProviderServiceDep) -> Result[ProviderTestResult]:
    return success(
        llm_provider_service.test_provider(provider_id, chat_client.test_connectivity)
    )
