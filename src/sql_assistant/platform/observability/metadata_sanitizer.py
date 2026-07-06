from __future__ import annotations

from collections.abc import Mapping, Sequence

SECRET_METADATA_VALUE = "[redacted]"
DEFAULT_METADATA_TEXT_LIMIT = 1000
SECRET_METADATA_KEYS = {
    "access_token",
    "api_key",
    "authorization",
    "cookie",
    "credential",
    "database_password",
    "encrypted_api_key",
    "encrypted_password",
    "fernet_key",
    "invitation_token",
    "jwt_secret_key",
    "password",
    "provider_key",
    "refresh_token",
    "secret",
    "smtp_password",
    "token",
    "token_hash",
}


def sanitize_metadata(
    metadata: Mapping[str, object] | None,
    *,
    max_text_chars: int = DEFAULT_METADATA_TEXT_LIMIT,
) -> dict[str, object]:
    """Return bounded metadata with obvious secret fields redacted."""

    if metadata is None:
        return {}
    return {
        str(key): _sanitize_metadata_value(str(key), value, max_text_chars=max_text_chars)
        for key, value in metadata.items()
    }


def _sanitize_metadata_value(
    key: str,
    value: object,
    *,
    max_text_chars: int,
) -> object:
    if _is_secret_metadata_key(key):
        return SECRET_METADATA_VALUE
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return _truncate_metadata_text(value, max_text_chars=max_text_chars)
    if isinstance(value, Mapping):
        return sanitize_metadata(value, max_text_chars=max_text_chars)
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [
            _sanitize_metadata_value("", item, max_text_chars=max_text_chars)
            for item in value
        ]
    return _truncate_metadata_text(str(value), max_text_chars=max_text_chars)


def _is_secret_metadata_key(key: str) -> bool:
    normalized_key = key.strip().lower()
    return normalized_key in SECRET_METADATA_KEYS


def _truncate_metadata_text(value: str, *, max_text_chars: int) -> str:
    if max_text_chars < 1:
        return ""
    if len(value) <= max_text_chars:
        return value
    if max_text_chars <= 3:
        return value[:max_text_chars]
    return f"{value[: max_text_chars - 3]}..."
