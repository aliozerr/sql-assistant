from sql_assistant.auth.email_verification import (
    create_email_verification_code,
    expire_active_email_verification_codes,
    generate_email_verification_code,
    get_valid_email_verification_code,
    hash_email_verification_code,
    verify_user_email_code,
)
from sql_assistant.auth.refresh_tokens import (
    as_utc_datetime,
    create_refresh_token,
    generate_refresh_token,
    get_valid_refresh_token,
    hash_refresh_token,
    revoke_refresh_token,
)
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
    "as_utc_datetime",
    "create_access_token",
    "create_email_verification_code",
    "create_refresh_token",
    "create_user",
    "decode_access_token",
    "expire_active_email_verification_codes",
    "generate_email_verification_code",
    "generate_refresh_token",
    "get_user_by_email",
    "get_user_by_id",
    "get_valid_email_verification_code",
    "get_valid_refresh_token",
    "hash_email_verification_code",
    "hash_password",
    "hash_refresh_token",
    "normalize_email",
    "revoke_refresh_token",
    "verify_user_email_code",
    "verify_password",
]
