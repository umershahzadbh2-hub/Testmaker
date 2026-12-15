"""Owner/staff app ki JSON API. Login wahi /api/teacher/login/; yahan sirf is_staff."""
import urllib.error
import urllib.request

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from django.utils.text import slugify

from . import aiusage, billing, teacher_push
from .models import Notification, Plan, Profile, School, Subscription
from .views_api import ApiError, _data, _ok, teacher_api

PLAN_NUMS = ("price", "period_days", "questions_per_month", "max_teachers", "max_books")


def owner(method):
    def deco(view):
        def inner(request, *a, **kw):
            if not request.user.is_staff:
                raise PermissionDenied("This app is for staff only.")
            return view(request, *a, **kw)
        return teacher_api(method)(inner)
    return deco


def _get(model, pk):
    obj = model.objects.filter(pk=pk).first()
    if not obj:
        raise Http404("Record not found.")
    return obj


def _int(value, label):
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n <= 10_000_000:
        raise ApiError(f"{label}: enter a valid number.", 400)
    return n


def _sum(qs):
    return qs.aggregate(t=Sum("amount_pkr"))["t"] or 0


def _school(s):
    sub = billing.current_subscription(s)
    key = s.gemini_api_key
    return {"id": s.pk, "name": s.name, "phone": s.phone, "address": s.address,
            "plan": (sub.plan if sub else billing.default_plan()).name,
            "expires": sub.expires.date().isoformat() if sub and sub.expires else "",
            "teachers": Profile.objects.filter(school=s).count(), "books": billing.books_count(s),
            "questions_month": billing.questions_used(s), "has_key": s.has_own_gemini_key,
            "key_hint": f"{key[:4]}…{key[-4:]}" if len(key) > 8 else ""}


@owner("GET")
def stats(request):
    subs = Subscription.objects.all()
    return _ok(schools=School.objects.count(), users=Profile.objects.count(),
               with_key=School.objects.exclude(gemini_key_enc="").count(),
               revenue_total=_sum(subs), revenue_month=_sum(subs.filter(created__gte=billing.month_start())),
               recent=[{"school": x.school.name, "plan": x.plan.name, "amount": x.amount_pkr,
                        "date": x.created.date().isoformat()}
                       for x in subs.filter(amount_pkr__gt=0).select_related("school", "plan").order_by("-created")[:15]])


@owner("GET")
def schools(request):
    qs = School.objects.filter(name__icontains=request.GET.get("q", "").strip()).order_by("-created")
    page = max(1, _int(request.GET.get("page", 1), "Page"))
    return _ok(items=[_school(s) for s in qs[(page - 1) * 30:page * 30]], more=qs.count() > page * 30)


@owner("POST")
def set_plan(request, pk):
    d = _data(request)
    days = _int(d["days"], "Days") if d.get("days") not in (None, "") else None
    amount = _int(d["amount"], "Amount") if d.get("amount") not in (None, "") else None
    if days == 0:
        raise ApiError("Days must be 1 or more.", 400)
    school = _get(School, pk)
    billing.assign_plan(school, _get(Plan, _int(d.get("plan"), "Plan")), days=days, amount=amount,
                        note=f"Admin app: {request.user.username}")
    return _ok(school=_school(school))


@owner("POST")
def set_key(request, pk):
    key = str(_data(request).get("key", "")).strip()
    if key and (len(key) < 20 or len(key) > 200 or " " in key):
        raise ApiError("That Gemini key does not look right.", 400)
    school = _get(School, pk)
    school.gemini_api_key = key          # khali = key hata do
    school.save(update_fields=["gemini_key_enc"])
    return _ok(school=_school(school))


def _plan(p):
    return {"id": p.pk, "name": p.name, "is_active": p.is_active, **{f: getattr(p, f) for f in PLAN_NUMS}}


@owner("GET")
def plans(request):
    return _ok(items=[_plan(p) for p in Plan.objects.all()])


@owner("POST")
def edit_plan(request, pk):
    d, p = _data(request), _get(Plan, pk)
    for f in PLAN_NUMS:
        if f in d:
            setattr(p, f, _int(d[f], f))
    if "is_active" in d:
        if p.is_default and not d["is_active"]:
            raise ApiError("The free/default plan cannot be deactivated.", 400)
        p.is_active = bool(d["is_active"])
    p.save()
    return _ok(plan=_plan(p))


def _text(d, key, label, limit=150):
    v = str(d.get(key, "")).strip()[:limit]
    if not v:
        raise ApiError(f"{label} is required.", 400)
    return v


def _password(value, user=None):
    try:
        validate_password(value, user)
    except ValidationError as e:
        raise ApiError(" ".join(e.messages), 400)


@owner("POST")
def new_plan(request):
    d = _data(request)
    name = _text(d, "name", "Plan name", 60)
    code = slugify(name)[:30]
    if not code or Plan.objects.filter(code=code).exists():
        raise ApiError("This name is taken or not valid (use English letters).", 400)
    nums = {f: _int(d.get(f) or 0, f) for f in PLAN_NUMS}
    nums["period_days"] = nums["period_days"] or 30
    return _ok(plan=_plan(Plan.objects.create(name=name, code=code, **nums)))


@owner("POST")
@transaction.atomic
def new_school(request):
    d = _data(request)
    name = _text(d, "name", "School name")
    username = _text(d, "username", "Username")
    password = str(d.get("password", ""))
    User = get_user_model()
    if User.objects.filter(username__iexact=username).exists():
        raise ApiError("This username already exists.", 400)
    _password(password)
    school = School.objects.create(name=name, phone=str(d.get("phone", "")).strip()[:30])
    user = User.objects.create_user(username=username, password=password)
    Profile.objects.update_or_create(user=user, defaults={
        "school": school, "role": Profile.ADMIN, "must_change_password": True})
    return _ok(school=_school(school))


@owner("GET")
def users(request, pk):
    rows = Profile.objects.filter(school=_get(School, pk)).select_related("user").order_by("user__username")
    return _ok(items=[{"id": p.user_id, "username": p.user.username, "role": p.role,
                       "active": p.user.is_active, "staff": p.user.is_staff} for p in rows])


def _target(request, pk):
    user = _get(get_user_model(), pk)
    if user.is_staff or user.is_superuser:
        raise ApiError("Staff accounts cannot be changed here.", 403)
    return user


@owner("POST")
def block_user(request, pk):
    user = _target(request, pk)
    user.is_active = not bool(_data(request).get("block"))
    user.save(update_fields=["is_active"])
    return _ok()


@owner("POST")
def reset_password(request, pk):
    user = _target(request, pk)
    password = str(_data(request).get("password", ""))
    _password(password, user)
    user.set_password(password)          # purane login token khud band ho jate hain
    user.save(update_fields=["password"])
    Profile.objects.filter(user=user).update(must_change_password=True)
    return _ok()


@owner("POST")
def test_key(request, pk):
    key = _get(School, pk).gemini_api_key
    if not key:
        raise ApiError("This school has no readable key of its own.", 400)
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                 headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=20):
            pass
    except urllib.error.HTTPError as e:
        raise ApiError(f"Key rejected (error {e.code}).", 400)
    except OSError:
        raise ApiError("Could not test the key. Please try again.", 502)
    return _ok()


@owner("GET")
def ai_report(request):
    start = billing.month_start()
    return _ok(month=aiusage.platform_summary(start=start), total=aiusage.platform_summary(),
               schools=aiusage.platform_by_school(start=start))


@owner("POST")
def notify(request):
    d = _data(request)
    title, body = _text(d, "title", "Title", 120), _text(d, "body", "Message", 300)
    schools = [_get(School, _int(d["school"], "School"))] if d.get("school") else list(School.objects.all())
    Notification.objects.bulk_create([Notification(school=s, kind="admin", title=title, body=body) for s in schools])
    for p in Profile.objects.filter(school__in=schools, user__push_tokens__isnull=False).select_related("user").distinct():
        teacher_push.notify_teacher(p.user, title, body, wait=False)
    return _ok(count=len(schools))
