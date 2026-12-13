"""API keys ko logs aur error messages se hatane ka kaam (kabhi screen ya file par na aayen)."""
import logging
import re

from django.conf import settings

_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),          # Google / Gemini keys
    re.compile(r"sk-ant-[0-9A-Za-z_\-]{10,}"),        # Anthropic keys
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9_\-:.=+/]{10,}"),                    # teacher app ka token
    re.compile(r"/api/teacher/print/[^/\s?\"']+"),                              # 5 minute wala print-link token
    re.compile(r"(?i)\b(password2?|old_password|new_password2?|token)(['\"]?\s*[:=]\s*['\"]?)[^\s'\",&}]{3,}"),
    re.compile(r"(?i)(x-goog-api-key|x-api-key|api[_-]?key|authorization)(['\"]?\s*[:=]\s*['\"]?)[^\s'\",&]{6,}"),
]


def redact(msg):
    msg = str(msg)
    from . import secrets_box          # schools ki apni keys (jo is process mein istemal hui hon)
    for k in (getattr(settings, "GEMINI_API_KEY", ""), getattr(settings, "ANTHROPIC_API_KEY", ""),
              getattr(settings, "SECRET_KEY", ""), getattr(settings, "FIELD_ENCRYPTION_KEY", ""),
              *secrets_box.known()):
        if k and len(k) > 6:
            msg = msg.replace(k, "***")
    for p in _PATTERNS[:2]:
        msg = p.sub("***", msg)
    msg = _PATTERNS[2].sub("Bearer ***", msg)
    msg = _PATTERNS[3].sub("/api/teacher/print/***", msg)
    msg = _PATTERNS[4].sub(lambda m: f"{m.group(1)}{m.group(2)}***", msg)
    return _PATTERNS[5].sub(lambda m: f"{m.group(1)}{m.group(2)}***", msg)


class RedactSecrets(logging.Filter):
    """Har log record (message aur traceback dono) se keys saaf karta hai."""

    def filter(self, record):
        try:
            record.msg = redact(record.getMessage())
            record.args = ()
            if record.exc_info:
                record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
                record.exc_info = None
            elif record.exc_text:
                record.exc_text = redact(record.exc_text)
        except Exception:
            record.msg, record.args = "(log message redacted)", ()
        return True
