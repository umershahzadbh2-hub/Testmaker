"""Subscription plans aur free quota (Step 29).

- Har School ka ek plan hota hai: chalti Subscription ka plan, warna default (Free) plan.
- Had ki value 0 = bila had.
- Roz ki generation requests: har user ki (plan.jobs_per_day; khali ho to settings.MAX_JOBS_PER_DAY).
- Mahine ke AI sawal: poore school ke (ghalat/radd jobs ginti mein nahi aati).
- Teachers aur books ki had: plan.max_teachers / plan.max_books.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Book, GenerationJob, Plan, Profile, Subscription

FREE_DEFAULTS = {"name": "Free", "price": 0, "period_days": 30, "jobs_per_day": None,
                 "questions_per_month": 300, "max_teachers": 3, "max_books": 5, "is_default": True, "sort_order": 1}


def default_plan():
    """Free plan. Admin ne na rakha ho (ya delete kar diya) to khud bana deta hai."""
    plan = Plan.objects.filter(is_default=True).order_by("sort_order", "id").first()
    if plan is None:
        plan, _ = Plan.objects.get_or_create(code="free", defaults=FREE_DEFAULTS)
        if not plan.is_default:
            plan.is_default = True
            plan.save(update_fields=["is_default"])
    return plan


def current_subscription(school):
    """Is waqt chalti subscription (ya None)."""
    now = timezone.now()
    return (Subscription.objects.filter(school=school, status=Subscription.ACTIVE, starts__lte=now)
            .filter(Q(expires__isnull=True) | Q(expires__gt=now))
            .select_related("plan").order_by("-starts", "-id").first())


def plan_for(school):
    sub = current_subscription(school)
    return sub.plan if sub else default_plan()


def month_start():
    return timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def jobs_per_day(school):
    """Roz ki had (0 = bila had)."""
    cap = plan_for(school).jobs_per_day
    return settings.MAX_JOBS_PER_DAY if cap is None else cap


def questions_used(school):
    """Is mahine school ne kitne sawal maange (failed/cancelled jobs ko chhor kar)."""
    rows = (GenerationJob.objects.filter(owner__profile__school=school, created__gte=month_start())
            .exclude(status__in=[GenerationJob.FAILED, GenerationJob.CANCELLED]).values_list("params", flat=True))
    return sum(int((p or {}).get("total_questions") or 0) for p in rows)


def questions_left(school):
    """Mahine ke kitne sawal baqi (None = bila had)."""
    cap = plan_for(school).questions_per_month
    return None if cap <= 0 else max(0, cap - questions_used(school))


def teachers_count(school):
    return Profile.objects.filter(school=school, role=Profile.TEACHER).count()


def books_count(school):
    # global library ki books kisi school ki had mein nahi ginti jatin
    return Book.objects.filter(owner__profile__school=school).exclude(scope=Book.GLOBAL).count()


def check_generate(school, requested):
    """Naye generation ke liye mahine ka quota kafi hai? Nahi to Roman Urdu paigham, warna None."""
    plan = plan_for(school)
    if plan.questions_per_month <= 0:
        return None
    left = questions_left(school)
    if requested > left:
        return (f"Mahine ka AI sawal quota kam hai: {plan.name} plan mein mahine ke {plan.questions_per_month} sawal hain, "
                f"{left} baqi hain (aap ne {requested} maange). Plan upgrade karein ya agle mahine ka intezar karein.")
    return None


def check_add_book(school):
    plan = plan_for(school)
    if plan.max_books and books_count(school) >= plan.max_books:
        return f"{plan.name} plan mein zyada se zyada {plan.max_books} books ho sakti hain. Plan upgrade karein."
    return None


def check_add_teacher(school):
    plan = plan_for(school)
    if plan.max_teachers and teachers_count(school) >= plan.max_teachers:
        return f"{plan.name} plan mein zyada se zyada {plan.max_teachers} teachers ho sakte hain. Plan upgrade karein."
    return None


@transaction.atomic
def assign_plan(school, plan, days=None, source=Subscription.SRC_ADMIN, note="", amount=None):
    """School ko plan do: purani chalti subscriptions band, nayi shuru. days=None to plan.period_days;
    free plan (price 0) par muddat nahi lagti. amount=None to rakam = plan.price (trial mein 0)."""
    now = timezone.now()
    Subscription.objects.filter(school=school, status=Subscription.ACTIVE).update(
        status=Subscription.CANCELLED, expires=now)
    if plan.is_default or plan.is_free and days is None:
        expires = None
    else:
        expires = now + timedelta(days=days if days is not None else plan.period_days)
    if amount is None:
        amount = 0 if source == Subscription.SRC_TRIAL else plan.price
    return Subscription.objects.create(school=school, plan=plan, source=source, starts=now, expires=expires,
                                       note=note, amount_pkr=amount)


def usage_summary(school):
    """Plan page aur API ke liye ek dict."""
    sub = current_subscription(school)
    plan = sub.plan if sub else default_plan()
    return {
        "plan": {"code": plan.code, "name": plan.name, "price": plan.price, "period_days": plan.period_days,
                 "is_free": plan.is_free},
        "expires": sub.expires if sub else None,
        "limits": {"jobs_per_day": settings.MAX_JOBS_PER_DAY if plan.jobs_per_day is None else plan.jobs_per_day,
                   "questions_per_month": plan.questions_per_month, "max_teachers": plan.max_teachers,
                   "max_books": plan.max_books},
        "usage": {"questions_this_month": questions_used(school), "teachers": teachers_count(school),
                  "books": books_count(school)},
    }
