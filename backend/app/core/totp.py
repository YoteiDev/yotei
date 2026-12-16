import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

PERIOD = 30
DIGITS = 6


def _pad(secret: str) -> str:
    return secret.upper() + "=" * (-len(secret) % 8)


def generate_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_code(secret: str, for_time: int | None = None, period: int = PERIOD, digits: int = DIGITS) -> str:
    key = base64.b32decode(_pad(secret), casefold=True)
    counter = (for_time if for_time is not None else int(time.time())) // period
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code % (10**digits)).zfill(digits)


def verify_totp(secret: str, code: str, window: int = 1, for_time: int | None = None) -> bool:
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != DIGITS:
        return False
    now = for_time if for_time is not None else int(time.time())
    return any(
        hmac.compare_digest(totp_code(secret, now + w * PERIOD), code) for w in range(-window, window + 1)
    )


def otpauth_url(secret: str, account: str, issuer: str = "Yotei") -> str:
    label = f"{quote(issuer)}:{quote(account)}"
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={PERIOD}"
