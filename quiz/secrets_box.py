"""School ki API keys ko DB mein encrypt karke rakhna (plain text kabhi nahi).

- Encryption key: settings.FIELD_ENCRYPTION_KEY (.env: FIELD_ENCRYPTION_KEY), na ho to SECRET_KEY se banti hai.
- Ahem: yeh key badli to purani saved keys parh nahi sakengi (decrypt "" deta hai, global key par fallback hota hai).
  Is liye FIELD_ENCRYPTION_KEY ek dafa likh kar mehfooz rakhein.
- remember()/known() logs se keys saaf karne ke liye (logfilters.redact).
"""
import base64
import hashlib
import threading

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

PREFIX = "enc1:"
_known = set()
_lock = threading.Lock()


def _fernet():
    secret = getattr(settings, "FIELD_ENCRYPTION_KEY", "") or settings.SECRET_KEY
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt(text):
    text = (text or "").strip()
    if not text:
        return ""
    remember(text)
    return PREFIX + _fernet().encrypt(text.encode()).decode()


def decrypt(token):
    """Galat/purani key ya kharab data par "" (kabhi exception nahi)."""
    if not token or not token.startswith(PREFIX):
        return ""
    try:
        text = _fernet().decrypt(token[len(PREFIX):].encode()).decode()
    except (InvalidToken, ValueError):
        return ""
    remember(text)
    return text


def mask(key):
    key = key or ""
    return "••••" if len(key) <= 8 else f"{key[:4]}…{key[-4:]}"


def remember(key):
    if key and len(key) > 6:
        with _lock:
            _known.add(key)


def known():
    with _lock:
        return list(_known)
