from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from sql_assistant.core.config import Settings


class SecretDecryptionError(ValueError):
    """Raised when encrypted secret data cannot be decrypted."""


def derive_fernet_key(raw_key: str) -> bytes:
    """Derive a Fernet-compatible key from an application secret."""

    digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _ordered_fernet_keys(settings: Settings) -> list[str]:
    """Return the active Fernet secrets, primary first, de-duplicated."""

    ordered: list[str] = []
    seen: set[str] = set()
    for raw_key in (settings.fernet_key, *settings.additional_fernet_keys):
        candidate = raw_key.strip()
        if candidate and candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)
    return ordered


def create_fernet(settings: Settings) -> MultiFernet:
    """Create a MultiFernet that encrypts with the primary key and decrypts with any.

    ``MultiFernet`` always encrypts using the first key, but decryption tries
    every key in order, which is what enables zero-downtime ``FERNET_KEY``
    rotation: add the old key to ``additional_fernet_keys`` and existing secrets
    keep decrypting while new writes use the rotated primary key.
    """

    keys = _ordered_fernet_keys(settings)
    if not keys:
        raise ValueError("At least one Fernet key must be configured.")
    return MultiFernet([Fernet(derive_fernet_key(key)) for key in keys])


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
