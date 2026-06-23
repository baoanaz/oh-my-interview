import base64
import hashlib
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import BusinessError, ErrorCode


@dataclass(frozen=True)
class EncryptedValue:
    nonce: str
    ciphertext: str


class ApiKeyEncryptionService:
    NONCE_BYTES = 12
    DEV_FALLBACK_KEY = "interview-guide-dev-only-provider-api-key-encryption"

    def __init__(
        self,
        *,
        api_key_encryption_key: str | None,
        require_encryption_key: bool = True,
        allow_fallback_encryption_key: bool = False,
    ) -> None:
        configured_key = self._resolve_configured_key(
            api_key_encryption_key,
            require_encryption_key=require_encryption_key,
            allow_fallback_encryption_key=allow_fallback_encryption_key,
        )
        self._aesgcm = AESGCM(self._resolve_key_bytes(configured_key))

    def encrypt(self, plain_text: str) -> EncryptedValue:
        try:
            nonce = os.urandom(self.NONCE_BYTES)
            ciphertext = self._aesgcm.encrypt(nonce, plain_text.encode("utf-8"), None)
            return EncryptedValue(
                nonce=base64.b64encode(nonce).decode("ascii"),
                ciphertext=base64.b64encode(ciphertext).decode("ascii"),
            )
        except Exception as exc:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_WRITE_FAILED,
                "加密 Provider API Key 失败",
            ) from exc

    def decrypt(self, nonce_base64: str, ciphertext_base64: str) -> str:
        try:
            nonce = base64.b64decode(nonce_base64)
            ciphertext = base64.b64decode(ciphertext_base64)
            plain_text = self._aesgcm.decrypt(nonce, ciphertext, None)
            return plain_text.decode("utf-8")
        except (InvalidTag, ValueError, UnicodeDecodeError) as exc:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                "解密 Provider API Key 失败，请检查 APP_AI_CONFIG_ENCRYPTION_KEY",
            ) from exc

    def _resolve_configured_key(
        self,
        configured_key: str | None,
        *,
        require_encryption_key: bool,
        allow_fallback_encryption_key: bool,
    ) -> str:
        if configured_key is not None and configured_key.strip():
            return configured_key
        if require_encryption_key:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                "APP_AI_CONFIG_ENCRYPTION_KEY 未配置，无法初始化 Provider API Key 加密",
            )
        if not allow_fallback_encryption_key:
            raise BusinessError(
                ErrorCode.PROVIDER_CONFIG_READ_FAILED,
                "APP_AI_CONFIG_ENCRYPTION_KEY 未配置，且未显式允许 Provider API Key 开发 fallback",
            )
        return self.DEV_FALLBACK_KEY

    def _resolve_key_bytes(self, configured_key: str) -> bytes:
        trimmed = configured_key.strip()
        try:
            decoded = base64.b64decode(trimmed, validate=True)
            if len(decoded) == 32:
                return decoded
        except ValueError:
            pass
        return hashlib.sha256(trimmed.encode("utf-8")).digest()
