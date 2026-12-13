"""Admin dashboard (Step 32): poore platform ke users, istemal aur revenue. Sirf staff (superuser/is_staff) dekh sakta hai.

Revenue Subscription.amount_pkr se banta hai (jo asal mein wasool hua). MRR: abhi chalti paid subscriptions ki qeemat
ko 30 din ke hisaab se barabar kiya gaya andaza.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import aiusage, billing
from .models import GenerationJob, Paper, Profile, Question, School, Subscription


def user_stats(now=None):
    now = now or timezone.now()
    User = get_user_model()
    ms = aiusage.month_start()
    week = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)
    active_ids = set(GenerationJob.objects.filter(created__gte=month_ago).values_list("owner_id", flat=True))
    active_ids |= set(Paper.objects.filter(created__gte=month_ago).values_list("owner_id", flat=True))
    return {
        "users": User.objects.count(),
        "users_active_account": User.objects.filter(is_active=True).count(),
        "new_users_month": User.objects.filter(date_joined__gte=ms).count(),
        "new_users_7d": User.objects.filter(date_joined__gte=week).count(),
        "school_admins": Profile.objects.filter(role=Profile.ADMIN, school__isnull=False).count(),
        "teachers": Profile.objects.filter(role=Profile.TEACHER).count(),
        "schools": School.objects.count(),
        "new_schools_month": School.objects.filter(created__gte=ms).count(),
        "active_users_30d": len(active_ids),
    }


def usage_stats():
    ms = aiusage.month_start()
    status = dict(GenerationJob.objects.filter(created__gte=ms).values_list("status").annotate(n=Count("id")))
    ai = aiusage.platform_summary(ms)
    return {
        "jobs_month": sum(status.values()),
        "jobs_done": status.get(GenerationJob.DONE, 0),
        "jobs_failed": status.get(GenerationJob.FAILED, 0),
        "questions_month": Question.objects.filter(generation__isnull=False, created__gte=ms).count(),
        "papers_month": Paper.objects.filter(created__gte=ms).count(),
        "ai": ai,
        "top_schools": aiusage.platform_by_school(ms)[:10],
    }


def _current_subs(now):
    return (Subscription.objects.filter(status=Subscription.ACTIVE, starts__lte=now)
            .filter(Q(expires__isnull=True) | Q(expires__gt=now)).select_related("plan", "school"))


def revenue_stats(now=None):
    now = now or timezone.now()
    ms = aiusage.month_start()
    paid = Subscription.objects.filter(amount_pkr__gt=0)
    month_rev = paid.filter(created__gte=ms).aggregate(t=Sum("amount_pkr"))["t"] or 0
    months = []
    for k in range(0, -6, -1):
        s, e = aiusage.month_start(k), aiusage.month_start(k + 1)
        months.append({"label": s.strftime("%b %Y"),
                       "revenue": paid.filter(created__gte=s, created__lt=e).aggregate(t=Sum("amount_pkr"))["t"] or 0,
                       "count": paid.filter(created__gte=s, created__lt=e).count()})
    current = list(_current_subs(now))
    mrr = Decimal(0)
    per_plan = {}
    for sub in current:
        per_plan[sub.plan.name] = per_plan.get(sub.plan.name, 0) + 1
        if sub.plan.price > 0 and sub.plan.period_days > 0:
            mrr += Decimal(sub.plan.price) * 30 / sub.plan.period_days
    school_ids_with_sub = {sub.school_id for sub in current}
    free_name = billing.default_plan().name
    per_plan[free_name] = per_plan.get(free_name, 0) + School.objects.exclude(pk__in=school_ids_with_sub).count()
    soon = [{"school": sub.school.name, "plan": sub.plan.name, "expires": sub.expires}
            for sub in current if sub.expires and sub.expires <= now + timedelta(days=7)]
    soon.sort(key=lambda r: r["expires"])
    ai_cost_pkr = aiusage.platform_summary(ms)["cost_pkr"]
    return {
        "month_revenue": month_rev, "total_revenue": paid.aggregate(t=Sum("amount_pkr"))["t"] or 0,
        "mrr": int(mrr.quantize(Decimal("1"))), "months": months,
        "plans": sorted(per_plan.items(), key=lambda kv: -kv[1]), "paying_schools": sum(1 for s in current if s.plan.price > 0),
        "expiring_soon": soon, "ai_cost_pkr": ai_cost_pkr, "margin_pkr": Decimal(month_rev) - ai_cost_pkr,
    }


def overview():
    return {"users": user_stats(), "usage": usage_stats(), "revenue": revenue_stats()}
