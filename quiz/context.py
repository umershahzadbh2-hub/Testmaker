from django.conf import settings

from . import access


def teacher_profile(request):
    """Har template me `profile` (School: naam/logo), `is_school_admin` aur `online_tests_enabled`."""
    ctx = {"online_tests_enabled": settings.ONLINE_TESTS_ENABLED}
    u = getattr(request, "user", None)
    if u is not None and u.is_authenticated:
        prof = access.ensure_profile(u)
        ctx["profile"] = prof.school
        ctx["is_school_admin"] = prof.role == prof.ADMIN
    return ctx
