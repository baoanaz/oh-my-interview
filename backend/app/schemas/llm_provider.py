from pydantic import BaseModel, Field, field_validator


class ProviderItem(BaseModel):
    id: str
    baseUrl: str
    maskedApiKey: str
    model: str
    embeddingModel: str | None = None
    embeddingDimensions: int | None = None
    supportsEmbedding: bool
    temperature: float | None = None
    defaultChatProvider: bool
    defaultEmbeddingProvider: bool


class CreateProviderRequest(BaseModel):
    id: str = Field(min_length=1)
    baseUrl: str = Field(min_length=1)
    apiKey: str = Field(min_length=1)
    model: str = Field(min_length=1)
    embeddingModel: str | None = None
    embeddingDimensions: int | None = None
    supportsEmbedding: bool | None = None
    temperature: float | None = None

    @field_validator("id", "baseUrl", "apiKey", "model")
    @classmethod
    def validate_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("不能为空")
        return value


class UpdateProviderRequest(BaseModel):
    baseUrl: str | None = None
    apiKey: str | None = None
    model: str | None = None
    embeddingModel: str | None = None
    embeddingDimensions: int | None = None
    supportsEmbedding: bool | None = None
    temperature: float | None = None


class ProviderTestResult(BaseModel):
    success: bool
    message: str
    model: str


class ProviderConnectivityTestRequest(BaseModel):
    id: str | None = None
    baseUrl: str | None = None
    apiKey: str | None = None
    model: str | None = None
    temperature: float | None = None


class DefaultProvider(BaseModel):
    defaultProvider: str | None = None
    defaultEmbeddingProvider: str | None = None


class AsrConfig(BaseModel):
    url: str
    model: str
    maskedApiKey: str
    language: str
    format: str
    sampleRate: int
    enableTurnDetection: bool
    turnDetectionType: str
    turnDetectionThreshold: float
    turnDetectionSilenceDurationMs: int


class TtsConfig(BaseModel):
    model: str
    maskedApiKey: str
    voice: str
    format: str
    sampleRate: int
    mode: str
    languageType: str
    speechRate: float
    volume: int


class AsrConfigRequest(BaseModel):
    url: str | None = None
    model: str | None = None
    apiKey: str | None = None
    language: str | None = None
    format: str | None = None
    sampleRate: int | None = None
    enableTurnDetection: bool | None = None
    turnDetectionType: str | None = None
    turnDetectionThreshold: float | None = None
    turnDetectionSilenceDurationMs: int | None = None


class TtsConfigRequest(BaseModel):
    model: str | None = None
    apiKey: str | None = None
    voice: str | None = None
    format: str | None = None
    sampleRate: int | None = None
    mode: str | None = None
    languageType: str | None = None
    speechRate: float | None = None
    volume: int | None = None
