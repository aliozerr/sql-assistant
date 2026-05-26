from __future__ import annotations

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.core.crypto import (
    SecretDecryptionError,
    decrypt_secret,
    derive_fernet_key,
    encrypt_secret,
)


def test_derive_fernet_key_returns_stable_fernet_key() -> None:
    first_key = derive_fernet_key("test-secret")
    second_key = derive_fernet_key("test-secret")

    assert first_key == second_key
    assert len(first_key) == 44


def test_encrypt_secret_returns_non_plaintext_value() -> None:
    settings = Settings(fernet_key="test-fernet-key")

    encrypted_secret = encrypt_secret("provider-api-key", settings)

    assert encrypted_secret != "provider-api-key"
    assert decrypt_secret(encrypted_secret, settings) == "provider-api-key"


def test_decrypt_secret_rejects_wrong_key() -> None:
    encrypted_secret = encrypt_secret("provider-api-key", Settings(fernet_key="first-key"))

    with pytest.raises(SecretDecryptionError):
        decrypt_secret(encrypted_secret, Settings(fernet_key="second-key"))
