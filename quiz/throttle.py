"""Upload par rate limit (Book Library Step 10): web aur teacher app ek hi hisaab share karte hain.

Cache key wahi hai jo teacher API (views_api._throttle) use karti hai ('tapi-rate:<scope>:<user id>'), is liye koi
user web aur app dono se bari bari bhej kar hadd se bach nahi sakta. Hadd settings.TEACHER_RATE_LIMITS se badli
ja sakti hai; (0, x) matlab bila had. Cache kharab ho to kaam rukta nahi (sirf log).
"""
import logging

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

MSG_RATE = "Bohat zyada koshishen ho gayin. Thori dair baad dobara koshish karein."
DEFAULT_LIMITS = {                  # scope: (kitni dafa, kitne second mein)
    "login_ip": (60, 600), "register": (20, 3600), "upload": (20, 3600),
    "generate": (30, 3600), "regenerate": (60, 3600), "password": (10, 3600), "qimport": (30, 3600), "pastpaper": (20, 3600),
    "scan_page": (1500, 3600), "scan_book": (30, 3600),       # ek page ek request; 400 pages ki kai books
}


def limit_for(scope):
    limits = {**DEFAULT_LIMITS, **(getattr(settings, "TEACHER_RATE_LIMITS", None) or {})}
    return limits.get(scope, (0, 0))


def hit(scope, who):
    """Ek koshish gino. Hadd paar ho to window (second) lautata hai, warna 0."""
    n, window = limit_for(scope)
    if not n:
        return 0
    key = f"tapi-rate:{scope}:{who}"
    try:
        if cache.add(key, 1, window):
            return 0
        try:
            count = cache.incr(key)
        except ValueError:                       # is beech key khatam ho gayi
            cache.set(key, 1, window)
            return 0
    except Exception:
        log.warning("rate limit cache kaam nahi kar rahi (%s)", scope)
        return 0
    return window if count > n else 0
