from django.conf import settings

from . import access
from .models import Notification


def teacher_profile(request):
    """Har template me `profile` (School: naam/logo), `is_school_admin` aur `online_tests_enabled`."""
    ctx = {"online_tests_enabled": settings.ONLINE_TESTS_ENABLED}
    u = getattr(request, "user", None)
    if u is not None and u.is_authenticated:
        prof = access.ensure_profile(u)
        ctx["profile"] = prof.school
        ctx["is_school_admin"] = prof.role == prof.ADMIN
        if ctx["is_school_admin"]:
            # plan khatam hone ki yaad dehani ka banner (Step 21)
            ctx["school_notices"] = list(Notification.objects.filter(school=prof.school, read_at__isnull=True)[:3])
    return ctx
