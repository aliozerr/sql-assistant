from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from sql_assistant.core.config import Settings


class SecretDecryptionError(ValueError):
    """Raised when encrypted secret data cannot be decrypted."""


def derive_fernet_key(raw_key: str) -> bytes:
    """Derive a Fernet-compatible key from an application secret."""

    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def create_fernet(settings: Settings) -> Fernet:
    """Create a Fernet instance from application settings."""

    return Fernet(derive_fernet_key(settings.fernet_key))


def encrypt_secret(secret: str, settings: Settings) -> str:
    """Encrypt a secret value for database storage."""

    fernet = create_fernet(settings)
    return fernet.encrypt(secret.encode("utf-8")).decode("utf-8")


def decrypt_secret(encrypted_secret: str, settings: Settings) -> str:
    """Decrypt a secret value from database storage."""

    fernet = create_fernet(settings)
    try:
        return fernet.decrypt(encrypted_secret.encode("utf-8")).decode("utf-8")
    except InvalidToken as error:
        raise SecretDecryptionError("Secret could not be decrypted.") from error
