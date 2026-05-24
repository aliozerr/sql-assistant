from sql_assistant.auth.security import (
    TokenClaims,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from sql_assistant.auth.service import (
    DuplicateUserEmailError,
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
    normalize_email,
)

__all__ = [
    "DuplicateUserEmailError",
    "TokenClaims",
    "authenticate_user",
    "create_access_token",
    "create_user",
    "decode_access_token",
    "get_user_by_email",
    "get_user_by_id",
    "hash_password",
    "normalize_email",
    "verify_password",
]
