import base64
import os

import pytest

from app.core.errors import BusinessError
from app.services.api_key_encryption_service import ApiKeyEncryptionService


def test_encrypt_decrypt_round_trip_with_human_readable_key() -> None:
    service = ApiKeyEncryptionService(api_key_encryption_key="local-dev-secret")

    encrypted = service.encrypt("sk-test-secret")

    assert encrypted.nonce
    assert encrypted.ciphertext
    assert encrypted.ciphertext != "sk-test-secret"
    assert len(base64.b64decode(encrypted.nonce)) == 12
    assert service.decrypt(encrypted.nonce, encrypted.ciphertext) == "sk-test-secret"


def test_encrypt_decrypt_round_trip_with_base64_32_byte_key() -> None:
    raw_key = os.urandom(32)
    configured_key = base64.b64encode(raw_key).decode("ascii")
    service = ApiKeyEncryptionService(api_key_encryption_key=configured_key)

    encrypted = service.encrypt("dashscope-key")

    assert service.decrypt(encrypted.nonce, encrypted.ciphertext) == "dashscope-key"


def test_missing_required_encryption_key_fails_fast() -> None:
    with pytest.raises(BusinessError) as exc_info:
        ApiKeyEncryptionService(api_key_encryption_key="", require_encryption_key=True)

    assert exc_info.value.code == 11004
    assert "APP_AI_CONFIG_ENCRYPTION_KEY 未配置" in exc_info.value.message


def test_explicit_dev_fallback_key_can_encrypt_and_decrypt() -> None:
    service = ApiKeyEncryptionService(
        api_key_encryption_key="",
        require_encryption_key=False,
        allow_fallback_encryption_key=True,
    )

    encrypted = service.encrypt("fallback-secret")

    assert service.decrypt(encrypted.nonce, encrypted.ciphertext) == "fallback-secret"


def test_decrypt_with_wrong_key_returns_provider_config_error() -> None:
    service = ApiKeyEncryptionService(api_key_encryption_key="correct-key")
    encrypted = service.encrypt("secret")
    wrong_service = ApiKeyEncryptionService(api_key_encryption_key="wrong-key")

    with pytest.raises(BusinessError) as exc_info:
        wrong_service.decrypt(encrypted.nonce, encrypted.ciphertext)

    assert exc_info.value.code == 11004
    assert "解密 Provider API Key 失败" in exc_info.value.message
