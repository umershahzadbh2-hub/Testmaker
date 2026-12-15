"""Owner/staff app ki JSON API. Login wahi /api/teacher/login/; yahan sirf is_staff."""
import csv
import io
import os
import shutil
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import Http404
from django.utils import timezone
from django.utils.text import slugify

from . import aiusage, billing, scans, teacher_push
from .access import school_of
from .library import GlobalBookForm, is_busy
from .models import Book, GenerationJob, Notification, Paper, Plan, Profile, Referral, School, Subscription
from .views_api import ApiError, _data, _ok, _throttle, teacher_api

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
    hints = [f"{k[:4]}…{k[-4:]}" if len(k) > 8 else "••••" for k in s.gemini_api_keys]
    return {"id": s.pk, "name": s.name, "phone": s.phone, "address": s.address,
            "plan": (sub.plan if sub else billing.default_plan()).name,
            "expires": sub.expires.date().isoformat() if sub and sub.expires else "",
            "teachers": Profile.objects.filter(school=s).count(), "books": billing.books_count(s),
            "questions_month": billing.questions_used(s), "has_key": s.has_own_gemini_key, "blocked": s.blocked_users is not None,
            "key_hints": hints, "key_hint": ", ".join(hints)}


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


def _clean_key(value):
    key = str(value or "").strip()
    if key and (len(key) < 20 or len(key) > 200 or any(c.isspace() for c in key)):
        raise ApiError("That Gemini key does not look right.", 400)
    return key


@owner("POST")
def add_key(request, pk):
    key = _clean_key(_data(request).get("key"))
    if not key:
        raise ApiError("Enter a Gemini key.", 400)
    school = _get(School, pk)
    keys = school.gemini_api_keys
    if key in keys:
        raise ApiError("This key is already added.", 400)
    if len(keys) >= School.MAX_GEMINI_KEYS:
        raise ApiError(f"A school can have at most {School.MAX_GEMINI_KEYS} keys.", 400)
    school.gemini_api_keys = keys + [key]
    school.save(update_fields=["gemini_key_enc"])
    return _ok(school=_school(school))


@owner("POST")
def remove_key(request, pk):
    index = _int(_data(request).get("index"), "Key number")
    school = _get(School, pk)
    keys = school.gemini_api_keys
    if not 0 <= index < len(keys):
        raise ApiError("That key was not found.", 404)
    del keys[index]
    school.gemini_api_keys = keys
    school.save(update_fields=["gemini_key_enc"])
    return _ok(school=_school(school))


@owner("POST")
def set_key(request, pk):
    """Sari keys ki jagah yeh ek key; khali = sab hata do."""
    key = _clean_key(_data(request).get("key", ""))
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
    keys = _get(School, pk).gemini_api_keys
    if not keys:
        raise ApiError("This school has no readable key of its own.", 400)
    failed = []
    for n, key in enumerate(keys, 1):
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                     headers={"x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=20):
                pass
        except urllib.error.HTTPError as e:
            failed.append(f"Key {n} rejected (error {e.code}).")
        except OSError:
            raise ApiError("Could not test the keys. Please try again.", 502)
    if failed:
        raise ApiError(" ".join(failed), 400)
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


def _day(dt):
    return timezone.localtime(dt).date().isoformat() if dt else ""


def _payments():
    return Subscription.objects.filter(amount_pkr__gt=0).select_related("school", "plan").order_by("-created")


def _payment(x):
    return {"school": x.school.name, "plan": x.plan.name, "amount": x.amount_pkr, "date": _day(x.created),
            "source": x.source, "note": x.note}


def _expiring():
    """30 din mein khatam hone wali, ya pichle 30 din mein khatam (aur school ne renew nahi kiya)."""
    now, span = timezone.now(), timedelta(days=30)
    rows = []
    for s in School.objects.all():
        current = billing.current_subscription(s)
        sub = current or s.subscriptions.filter(expires__lte=now).order_by("-expires", "-id").first()
        if sub and sub.expires and not sub.plan.is_free and now - span <= sub.expires <= now + span:
            rows.append(sub)
    return sorted(rows, key=lambda x: x.expires)


@owner("GET")
def money(request):
    months = {}
    for x in _payments():
        key = _day(x.created)[:7]
        months[key] = months.get(key, 0) + x.amount_pkr
    return _ok(
        expiring=[{"id": x.pk, "school": x.school.name, "plan": x.plan.name, "price": x.plan.price,
                   "expires": _day(x.expires), "expired": x.expires <= timezone.now()} for x in _expiring()],
        payments=[_payment(x) for x in _payments()[:200]],
        months=[{"month": m, "amount": months[m]} for m in sorted(months)[-12:]],
        referrals=[{"from": r.referrer.name, "to": r.referred.name, "status": r.status, "days": r.reward_days,
                    "date": _day(r.created)} for r in Referral.objects.select_related("referrer", "referred")[:200]])


@owner("GET")
def export(request):
    def safe(v):                       # Excel formula injection se bachao
        return "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["date", "school", "plan", "amount", "source", "note"])
    for x in _payments():
        p = _payment(x)
        w.writerow([safe(p[k]) for k in ("date", "school", "plan", "amount", "source", "note")])
    return _ok(csv=out.getvalue())


def _due(pk):
    sub = _get(Subscription, pk)
    if sub.pk not in [x.pk for x in _expiring()]:
        raise ApiError("This subscription is no longer due. Refresh the list.", 400)
    return sub


@owner("POST")
def renew(request, pk):
    sub, d = _due(pk), _data(request)
    amount = _int(d["amount"], "Amount") if d.get("amount") not in (None, "") else None
    left = max(0, (sub.expires - timezone.now()).days)      # baqi din zaya na hon
    billing.assign_plan(sub.school, sub.plan, days=sub.plan.period_days + left, amount=amount,
                        note=f"Renewed in admin app: {request.user.username}")
    return _ok()


@owner("POST")
def remind(request, pk):
    sub = _due(pk)
    title = "Plan renewal reminder"
    body = f"Your {sub.plan.name} plan expiry date is {_day(sub.expires)}. Please renew it."
    Notification.objects.create(school=sub.school, kind="admin", title=title, body=body)
    for p in Profile.objects.filter(school=sub.school, role=Profile.ADMIN).select_related("user"):
        teacher_push.notify_teacher(p.user, title, body, wait=False)
    return _ok()


@owner("POST")
@transaction.atomic
def block_school(request, pk):
    """blocked_users: None = school chalu; list = school block, aur yeh users is block se band hue."""
    school = _get(School, pk)
    User = get_user_model()
    if _data(request).get("block"):
        if school.blocked_users is None:
            members = User.objects.filter(profile__school=school, is_active=True, is_staff=False, is_superuser=False)
            school.blocked_users = list(members.values_list("pk", flat=True))
            User.objects.filter(pk__in=school.blocked_users).update(is_active=False)
    else:                                # pehle se alag block kiye users band hi rehte hain
        User.objects.filter(pk__in=school.blocked_users or []).update(is_active=True)
        school.blocked_users = None
    school.save(update_fields=["blocked_users"])
    return _ok(school=_school(school))


@owner("GET")
def inactive(request):
    """N din se koi paper, AI request ya book upload nahi (N din se purane schools)."""
    days = _int(request.GET.get("days", 30), "Days") or 30
    since = timezone.now() - timedelta(days=days)
    active = set()
    for model, field in ((Paper, "created"), (GenerationJob, "created"), (Book, "uploaded")):
        active.update(model.objects.filter(**{f"{field}__gte": since})
                      .values_list("owner__profile__school_id", flat=True))
    qs = School.objects.filter(created__lt=since).exclude(pk__in=[x for x in active if x]).order_by("name")
    return _ok(items=[_school(s) for s in qs[:200]])


def _book(b):
    return {"id": b.pk, "title": b.title, "class_name": b.class_name, "subject": b.subject_name,
            "board": b.board, "pages": b.page_count, "chapters": b.chapters.count(),
            "published": b.status == Book.READY}


@owner("GET")
def books(request):
    return _ok(items=[_book(b) for b in Book.objects.filter(scope=Book.GLOBAL).order_by("-uploaded")[:200]])


@owner("POST")
def new_book(request):
    """multipart: title, class_name, subject_name, board, file. Web wala hi form aur PDF checks."""
    _throttle(request, "upload")
    data = request.POST.copy()
    data["status"] = Book.DRAFT                  # chapters lagane ke baad publish karein
    form = GlobalBookForm(data, request.FILES)
    if not form.is_valid():
        raise ApiError(f"Check these fields: {', '.join(form.errors)}. The file must be a real PDF, "
                       "without a password and within the size limit.", 400)
    b = form.save(commit=False)
    b.owner, b.scope, b.source, b.subject = request.user, Book.GLOBAL, Book.PDF, None
    b.page_count = form.page_count
    b.save()
    return _ok(book=_book(b))


@owner("POST")
def book_action(request, pk):
    b = Book.objects.filter(pk=pk, scope=Book.GLOBAL).first()
    if not b:
        raise Http404("Book not found.")
    action = _data(request).get("action")
    if action in ("publish", "draft"):
        b.status = Book.READY if action == "publish" else Book.DRAFT
        b.save(update_fields=["status"])
    elif action == "delete":
        if is_busy(b):
            raise ApiError("A question request is running on this book. Try again later.", 400)
        scans.delete_book_files(b)
        b.delete()
    else:
        raise ApiError("Unknown action.", 400)
    return _ok()


@owner("GET")
def health(request):
    now = timezone.now()
    jobs = GenerationJob.objects
    failed = jobs.filter(status=GenerationJob.FAILED, created__gte=now - timedelta(days=7))
    stuck = jobs.filter(status__in=[GenerationJob.QUEUED, GenerationJob.RUNNING],
                        created__lt=now - timedelta(minutes=settings.JOB_TIMEOUT_MINUTES))
    path = settings.MEDIA_ROOT if os.path.isdir(settings.MEDIA_ROOT) else settings.BASE_DIR
    disk = shutil.disk_usage(path)
    return _ok(
        disk_used_percent=round(disk.used * 100 / disk.total), disk_free_gb=round(disk.free / 1024 ** 3, 1),
        failed_day=failed.filter(created__gte=now - timedelta(days=1)).count(), failed_week=failed.count(),
        stuck=stuck.count(), global_key=bool(settings.GEMINI_API_KEY), push=teacher_push.is_configured(),
        errors=[{"school": school_of(j.owner).name, "book": j.book.title, "message": j.message[:200],
                 "date": _day(j.created)} for j in failed.select_related("book", "owner").order_by("-created")[:30]])
