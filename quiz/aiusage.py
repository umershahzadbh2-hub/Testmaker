"""AI token aur kharcha ka hisaab (Step 31).

- services.py ke provider functions har kamyab call ke baad record() bulate hain.
- Kis school/user/job ka kharcha hai: context() se thread-local mein rakha jata hai (run_generation / regenerate_question lagate hain).
- Hisaab likhne mein koi ghalti aaye to AI ka kaam kabhi nahi rukta (sirf log).
- Qeematein (USD per 1 million tokens) settings/.env se: AI_PRICE_INPUT_PER_M, AI_PRICE_OUTPUT_PER_M (dono providers ke liye),
  ya provider-wise GEMINI_PRICE_*/ANTHROPIC_PRICE_*. Yeh andaza hain; apne provider ki asal qeemat .env mein likhein.
"""
import logging
import threading
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from .models import AIUsage

log = logging.getLogger(__name__)
_local = threading.local()
MILLION = Decimal(1_000_000)


@contextmanager
def context(school_id=None, user_id=None, job_id=None, kind=AIUsage.GENERATE):
    """Is block ke andar ki AI calls is school/user/job ke naam likhi jayengi."""
    prev = getattr(_local, "ctx", None)
    _local.ctx = {"school_id": school_id, "user_id": user_id, "job_id": job_id, "kind": kind}
    try:
        yield
    finally:
        _local.ctx = prev


def current():
    """Maujooda AI context ({school_id, user_id, job_id, kind}); context na ho to khali dict."""
    return dict(getattr(_local, "ctx", None) or {})


def prices(provider):
    """(input, output) USD per 1M tokens."""
    return Decimal(str(settings.AI_PRICES.get(provider, (0, 0))[0])), Decimal(str(settings.AI_PRICES.get(provider, (0, 0))[1]))


def cost_usd(provider, input_tokens, output_tokens):
    pin, pout = prices(provider)
    return ((Decimal(input_tokens) * pin + Decimal(output_tokens) * pout) / MILLION).quantize(Decimal("0.000001"))


def record(provider, model, input_tokens, output_tokens):
    """Ek kamyab call likho. Kabhi exception nahi uthata."""
    try:
        ctx = getattr(_local, "ctx", None) or {}
        i, o = int(input_tokens or 0), int(output_tokens or 0)
        if not (i or o):
            return None
        # savepoint: likhna fail ho to bahar ki transaction (MySQL par) kharab na ho
        with transaction.atomic():
            return AIUsage.objects.create(
                school_id=ctx.get("school_id"), user_id=ctx.get("user_id"), job_id=ctx.get("job_id"),
                kind=ctx.get("kind", AIUsage.GENERATE), provider=provider, model=(model or "")[:80],
                input_tokens=i, output_tokens=o, cost_usd=cost_usd(provider, i, o))
    except Exception as e:                       # hisaab ki ghalti se kaam nahi rukna chahiye
        log.warning("AI usage likhne mein masla: %s: %s", type(e).__name__, str(e)[:200])
        return None


def to_pkr(usd):
    return (Decimal(usd or 0) * Decimal(str(settings.USD_TO_PKR))).quantize(Decimal("0.01"))


def month_start(offset=0):
    """Is mahine ki pehli tareekh (offset=-1: pichla mahina)."""
    now = timezone.localtime()
    y, m = now.year, now.month + offset
    while m < 1:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return timezone.make_aware(datetime(y, m, 1), timezone.get_current_timezone())


def _totals(qs):
    t = qs.aggregate(calls=Count("id"), inp=Sum("input_tokens"), out=Sum("output_tokens"), usd=Sum("cost_usd"))
    usd = t["usd"] or Decimal(0)
    inp, out = t["inp"] or 0, t["out"] or 0
    return {"calls": t["calls"] or 0, "input_tokens": inp, "output_tokens": out, "total_tokens": inp + out,
            "cost_usd": usd, "cost_pkr": to_pkr(usd)}


def summary(school, start=None, end=None):
    """School ka kul: calls, tokens, kharcha (start <= created < end)."""
    qs = AIUsage.objects.filter(school=school)
    if start:
        qs = qs.filter(created__gte=start)
    if end:
        qs = qs.filter(created__lt=end)
    return _totals(qs)


def platform_summary(start=None, end=None):
    """Sab schools ka kul (admin dashboard): calls, tokens, kharcha."""
    qs = AIUsage.objects.all()
    if start:
        qs = qs.filter(created__gte=start)
    if end:
        qs = qs.filter(created__lt=end)
    return _totals(qs)


def job_summary(job):
    return _totals(AIUsage.objects.filter(job=job))


def by_user(school, start=None):
    """[{username, calls, tokens, cost_usd, cost_pkr}] kharche ke hisaab se."""
    qs = AIUsage.objects.filter(school=school)
    if start:
        qs = qs.filter(created__gte=start)
    rows = qs.values("user__username").annotate(calls=Count("id"), inp=Sum("input_tokens"), out=Sum("output_tokens"),
                                                 usd=Sum("cost_usd")).order_by("-usd", "user__username")
    return [{"username": r["user__username"] or "-", "calls": r["calls"], "tokens": (r["inp"] or 0) + (r["out"] or 0),
             "cost_usd": r["usd"] or Decimal(0), "cost_pkr": to_pkr(r["usd"])} for r in rows]


def by_month(school, months=6):
    """Pichle `months` mahine (naya pehle), khali mahine bhi."""
    out = []
    for k in range(0, -months, -1):
        s, e = month_start(k), month_start(k + 1)
        out.append({"label": s.strftime("%b %Y"), **summary(school, s, e)})
    return out


def platform_by_school(start=None):
    """Sab schools ka kharcha (admin dashboard, Step 32 ke liye): [{school_id, school, calls, tokens, cost_usd, cost_pkr}]."""
    qs = AIUsage.objects.all()
    if start:
        qs = qs.filter(created__gte=start)
    rows = qs.values("school_id", "school__name").annotate(
        calls=Count("id"), inp=Sum("input_tokens"), out=Sum("output_tokens"), usd=Sum("cost_usd")).order_by("-usd")
    return [{"school_id": r["school_id"], "school": r["school__name"] or "-", "calls": r["calls"],
             "tokens": (r["inp"] or 0) + (r["out"] or 0), "cost_usd": r["usd"] or Decimal(0),
             "cost_pkr": to_pkr(r["usd"])} for r in rows]
