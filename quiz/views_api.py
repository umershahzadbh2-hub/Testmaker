"""Teacher Android app ki JSON API (plain JsonResponse, DRF nahi).

Phase T1: token login, logout, me, register, school logo.
Phase T2: dashboard, subjects, books (list, detail, upload, file download, delete).
Phase T5: chapters (list, add, edit, delete, auto-detect preview, replace).
Phase T6-A: sawal generate (job banana + shuru) aur jobs (list, detail, status, start/retry, cancel).
Phase T7: review (list, approve, bulk, approve-all, edit, delete, regenerate).
Phase T8: question bank (list + filters, khud sawal likhna, edit, approve/unapprove).
Phase Q2: question bank Excel/CSV export, import (jaanch ya asli), sample file (quiz/qbank.py, quiz/qbank_io.py).
Phase T9: papers (list, banana, job se banana, detail, edit, delete, add/swap/remove/move, candidates).
Phase T10: paper PDF / answer key, chhota signed print-link (salt teacher-print-v1) aur uska HTML page + logo.
Phase T13: teachers (list/create/toggle), school + logo, profile name, password, delete-account.
Phase T11: push token (POST/DELETE push-token/), logout par device ka token hatna.
Phase T15: rate limit (_throttle), halka gzip (quiz/middleware.py), logs se token/password saaf.
Phase T14: app-info (kam az kam app version + madad ka text), bina token ke.
Baqi phases (T2...) isi file ke helpers aur `teacher_api` decorator par khade hongay.

Usool:
- Auth: `Authorization: Bearer TOKEN` (Django signing, salt teacher-api-v1, 30 din). Session/cookie
  se kuch nahi hota, is liye CSRF ka sawal hi nahi (views csrf_exempt).
- Token mein password-hash ka nishan hota hai: password badalte hi purane token khud band.
- Jawab hamesha JSON: kamyabi {ok: true, ...}, nakami {ok: false, error: "..."}.
- Access ka koi naya logic nahi: access.py (ensure_profile, school_of, is_school_admin) hi use hota hai.
"""
import hashlib
import json
import logging
import mimetypes
import random
import re
import threading
from datetime import timedelta
from types import SimpleNamespace
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.storage import default_storage
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Sum, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.csrf import csrf_exempt

from . import errors, access, aiusage, billing, lastsettings, paper_lang, pastpaper, presets, qbank, qbank_io, quick, referral, scans, services, teacher_push, library
from . import views as web            # _jobs_left aur LIST_PER_PAGE web ke saath ek hi rahein
from .forms import (SignupForm, QuickPaperForm, BookForm, GenerateForm, PaperBuildForm, PaperEditForm, PaperForm, ProfileForm, QuestionForm,
                    ReviewEditForm, SubjectForm, TeacherForm)
from .models import Book, BookPage, Chapter, GenerationJob, Notification, Profile, Question, TeacherPushToken

log = logging.getLogger(__name__)

TOKEN_SALT = "teacher-api-v1"
TOKEN_DAYS = 30
MAX_LOGIN_FAILS = 5                 # itni galat koshish ke baad lock
LOCK_SECONDS = 15 * 60              # lock itni der (pehli galti se gina jata hai)

MSG_LOGIN_AGAIN = "Dobara login karein."
MSG_BAD_LOGIN = "Username ya password galat hai."
MSG_LOCKED = "Bohat zyada galat koshish ho gayin. 15 minute baad dobara koshish karein."
MSG_INACTIVE = "Aap ka account band hai, school admin se rabta karein."
MSG_ADMIN_ONLY = "Yeh kaam sirf school admin kar sakta hai."
MSG_SERVER = errors.SERVER


class ApiError(Exception):
    """View se saaf Roman Urdu error bhejne ke liye: raise ApiError("...", 400)."""

    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


# ---------------------------------------------------------------- helpers
def _ok(_status=200, **payload):
    return JsonResponse({"ok": True, **payload}, status=_status)


def _err(message, status=400, **extra):
    return JsonResponse({"ok": False, "error": message, **extra}, status=status)


def _data(request):
    """Request ka body dict mein: JSON ya form (multipart / urlencoded)."""
    if (request.META.get("CONTENT_TYPE") or "").startswith("application/json"):
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise ApiError("Bheja hua data samajh nahi aaya.", 400)
        if not isinstance(body, dict):
            raise ApiError("Bheja hua data samajh nahi aaya.", 400)
        return body
    return request.POST.dict()


# ---------------------------------------------------------------- token
def _pw_stamp(user):
    """Password-hash ka chhota nishan. Password badle to nishan badal jata hai aur purana token band."""
    return salted_hmac(TOKEN_SALT + ".pw", user.password).hexdigest()[:24]


def make_token(user):
    return signing.dumps({"u": user.pk, "s": _pw_stamp(user)}, salt=TOKEN_SALT, compress=False)


def user_from_token(token):
    """Token theek aur abhi tak chalta ho to user, warna None. (is_active yahan nahi dekha jata.)"""
    try:
        payload = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_DAYS * 24 * 3600)
        pk, stamp = payload["u"], payload["s"]
    except (signing.BadSignature, KeyError, TypeError):      # SignatureExpired bhi BadSignature hai
        return None
    user = get_user_model().objects.filter(pk=pk).first()
    if user is None or not constant_time_compare(stamp, _pw_stamp(user)):
        return None
    return user


def _bearer(request):
    parts = (request.META.get("HTTP_AUTHORIZATION") or "").split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


# ---------------------------------------------------------------- decorators
def _nostore(resp):
    resp.setdefault("Cache-Control", "private, no-store")
    return resp


def _wrap(view, methods, needs_token, admin_only):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            if request.method not in methods:
                resp = _err("Yeh tareeqa is address par nahi chalta.", 405)
                resp["Allow"] = ", ".join(methods)
                resp.setdefault("Cache-Control", "private, no-store")
                return resp
            if needs_token:
                token = _bearer(request)
                user = user_from_token(token) if token else None
                if user is None:
                    return _nostore(_err(MSG_LOGIN_AGAIN, 401, code="auth"))
                if not user.is_active:
                    return _nostore(_err(MSG_INACTIVE, 403, code="inactive"))
                request.user = user                      # session wala user nahi, token wala
                request.school = access.school_of(user)
                request.is_school_admin = access.is_school_admin(user)
                if admin_only and not request.is_school_admin:
                    raise PermissionDenied(MSG_ADMIN_ONLY)
            resp = view(request, *args, **kwargs)
        except ApiError as e:
            resp = _err(e.message, e.status, **e.extra)
        except PermissionDenied as e:
            resp = _err(str(e) or MSG_ADMIN_ONLY, 403)
        except Http404 as e:
            msg = str(e)                                  # Django ka English "No X matches..." na dikhayein
            resp = _err(errors.NOT_FOUND if not msg or "matches the given query" in msg else msg, 404)
        except Exception:                                # asli wajah log mein (keys redact hoti hain)
            log.exception("teacher api error: %s %s", request.method, request.path)
            resp = _err(MSG_SERVER, 500)
        resp.setdefault("Cache-Control", "private, no-store")
        return resp
    return csrf_exempt(wrapper)


def public_api(*methods):
    """Bina token wali API (login, register)."""
    return lambda view: _wrap(view, methods or ("GET",), needs_token=False, admin_only=False)


def teacher_api(*methods, admin=False):
    """Token wali API. View ko request.user, request.school, request.is_school_admin milte hain.
    admin=True ho to teacher ko 403."""
    return lambda view: _wrap(view, methods or ("GET",), needs_token=True, admin_only=admin)


# ---------------------------------------------------------------- rate limit (Phase T15)
MSG_RATE = "Bohat zyada koshishen ho gayin. Thori dair baad dobara koshish karein."
from .throttle import DEFAULT_LIMITS as _DEFAULT_LIMITS      # web ke saath ek hi hadden (quiz/throttle.py)


def _throttle(request, scope, who=None):
    """Hadd paar ho to 429. who na ho to IP. Hadd settings.TEACHER_RATE_LIMITS = {scope: (n, seconds)} se
    badli ja sakti hai; (0, x) matlab bila had. Cache kharab ho to kaam rukta nahi (sirf log)."""
    limits = {**_DEFAULT_LIMITS, **(getattr(settings, "TEACHER_RATE_LIMITS", None) or {})}
    n, window = limits.get(scope, (0, 0))
    if not n:
        return
    key = f"tapi-rate:{scope}:{who if who is not None else _client_ip(request)}"
    try:
        if cache.add(key, 1, window):
            return
        try:
            count = cache.incr(key)
        except ValueError:                       # is beech key khatam ho gayi
            cache.set(key, 1, window)
            return
    except Exception:
        log.warning("rate limit cache kaam nahi kar rahi (%s)", scope)
        return
    if count > n:
        raise ApiError(MSG_RATE, 429, code="rate_limited", retry_after=window)


# ---------------------------------------------------------------- lockout
def _client_ip(request):
    if getattr(settings, "SECURE_PROXY_SSL_HEADER", None):       # nginx ke peeche: uska lagaya hua aakhri hissa
        xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if xff:
            return xff.split(",")[-1].strip()[:45]
    return (request.META.get("REMOTE_ADDR") or "")[:45]


def _lock_key(username, ip):
    return "tapi-login:" + hashlib.sha256(f"{username.lower()}|{ip}".encode()).hexdigest()


def _fail_count(key):
    try:
        return cache.get(key, 0)
    except Exception:
        log.warning("login lockout cache parh nahi saka")
        return 0


def _register_fail(key):
    try:
        n = cache.get(key, 0) + 1
        cache.set(key, n, LOCK_SECONDS)          # lock aakhri galti se LOCK_SECONDS tak
        return n
    except Exception:
        log.warning("login lockout cache likh nahi saka")
        return 0


def _clear_fails(key):
    try:
        cache.delete(key)
    except Exception:
        pass


# ---------------------------------------------------------------- payloads
def school_json(school):
    # logo badle to ?v= badalta hai, taake app purani tasveer cache se na dikhaye
    ver = hashlib.md5(school.logo.name.encode()).hexdigest()[:8] if school.logo else ""
    return {
        "id": school.pk, "name": school.name, "address": school.address, "phone": school.phone,
        "has_logo": bool(school.logo),
        "logo_url": f"/api/teacher/logo/?v={ver}" if school.logo else "",   # Bearer token ke sath khulta hai
    }


def me_payload(user):
    prof = access.ensure_profile(user)
    school = prof.school
    return {
        "id": user.pk,
        "username": user.get_username(),
        "name": user.first_name or user.get_username(),
        "role": prof.role,
        "is_admin": prof.role == Profile.ADMIN,
        "must_change_password": prof.must_change_password,
        "school": school_json(school),
    }


def _token_reply(user, status=200):
    return _ok(status, token=make_token(user), expires_in_days=TOKEN_DAYS, me=me_payload(user))


def _form_error(form):
    fields = {k: [str(m) for m in v] for k, v in form.errors.items()}
    first = next((m for v in fields.values() for m in v), "Maloomat theek nahi.")
    return ApiError(first, 400, fields=fields)


# ---------------------------------------------------------------- endpoints
@public_api("POST")
def login(request):
    _throttle(request, "login_ip")
    data = _data(request)
    username = str(data.get("username", "")).strip()[:150]
    password = str(data.get("password", ""))
    if not username or not password:
        raise ApiError("Username aur password likhein.", 400)

    key = _lock_key(username, _client_ip(request))
    if _fail_count(key) >= MAX_LOGIN_FAILS:
        raise ApiError(MSG_LOCKED, 429, code="locked")

    user = authenticate(request, username=username, password=password)   # band account par None
    if user is None:
        # band account: password sahi ho tabhi batayein (warna username ka pata chal jata hai)
        inactive = get_user_model().objects.filter(username=username, is_active=False).first()
        if inactive is not None and inactive.check_password(password):
            raise ApiError(MSG_INACTIVE, 403, code="inactive")
        if _register_fail(key) >= MAX_LOGIN_FAILS:
            raise ApiError(MSG_LOCKED, 429, code="locked")
        raise ApiError(MSG_BAD_LOGIN, 401)
    _clear_fails(key)
    return _token_reply(user)


@teacher_api("POST")
def logout(request):
    # Token stateless hai (server par kuch store nahi), is liye asli logout app token mita kar karti hai.
    # Body mein push_token ho to us device ka push token bhi hat jata hai (T11); is ke bina bhi logout chalta hai.
    try:
        push_token = _data(request).get("push_token")
    except ApiError:
        push_token = None
    if push_token:
        try:
            with transaction.atomic():
                teacher_push.remove_token(request.user, push_token)
        except Exception:                    # push ka masla logout ko kabhi nahi rokta
            log.warning("logout par push token hata nahi saka")
    return _ok(message="Logout ho gaya.")


@teacher_api("GET")
def me(request):
    return _ok(me=me_payload(request.user))


@public_api("POST")
def register(request):
    """School admin signup: wahi UserCreationForm jo web ke views.signup mein hai."""
    _throttle(request, "register")
    data = _data(request)
    password = str(data.get("password", ""))
    form = SignupForm({
        "username": str(data.get("username", "")).strip(),
        "password1": password,
        "password2": str(data.get("password2", password)),
        "referral_code": str(data.get("referral_code", "")).strip()[:20],
        "email": str(data.get("email", "")).strip()[:254],
    })
    if not form.is_valid():
        raise _form_error(form)
    school_name = str(data.get("school_name", "")).strip()[:150]
    with transaction.atomic():
        user = form.save()
        Profile.objects.get_or_create(user=user, defaults={"institute_name": school_name})
        prof = access.ensure_profile(user)          # School banta hai, yeh user uska admin
        try:
            referral.attach(prof.school, form.cleaned_data.get("referral_code"), ip=web.client_ip(request))
        except ValueError as e:                     # signup na rukay (code abhi hat gaya ho wagairah)
            log.info("referral attach nahi hua: %s", e)
    return _token_reply(user, 201)


@teacher_api("GET")
def logo(request):
    """Apne school ka logo (views.logo_file jaisi hi shartein, lekin Bearer token se)."""
    school = request.school
    if not school.logo:
        raise Http404("Logo nahi mila.")
    ctype = mimetypes.guess_type(school.logo.name)[0] or ""
    if ctype not in ("image/png", "image/jpeg", "image/webp"):
        raise Http404("Logo nahi mila.")
    try:
        fh = school.logo.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404("Logo nahi mila.")
    resp = FileResponse(fh, content_type=ctype)
    resp["Cache-Control"] = "private, max-age=3600"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ================================================================ Phase T2: library
def _obj(qs, pk, missing):
    """qs mein se ek object, warna 404 (saaf Roman Urdu message ke sath)."""
    try:
        return qs.get(pk=pk)
    except qs.model.DoesNotExist:
        raise Http404(missing)


def _need_admin(request, message=MSG_ADMIN_ONLY):
    if not request.is_school_admin:
        raise PermissionDenied(message)


def _managed_book(request, pk):
    """Nazar na aaye to 404; nazar aaye magar badalne ki ijazat na ho to 403."""
    book = _obj(access.books_for(request.user), pk, "Book nahi mili.")
    access.require_manage_book(request.user, book)
    return book


def _book_counts(user):
    """Sawal sirf apne school ke ginte hain (global book par har school ke alag)."""
    mine = Q(questions__owner__profile__school=access.school_of(user))
    return {"nq": Count("questions", filter=mine, distinct=True), "nc": Count("chapters", distinct=True)}


def _iso(dt):
    return dt.isoformat() if dt else None


def subject_json(s):
    d = {"id": s.pk, "name": s.name}
    if hasattr(s, "n"):
        d["n_questions"] = s.n
    return d


def book_json(b, user):
    """b par nq (sawal) aur nc (chapters) annotate ho to unhein bhi dete hain.
    can_edit / can_delete wohi rule hai jo web par (access.can_manage_book)."""
    manage = access.can_manage_book(user, b)
    d = {"id": b.pk, "title": b.title, "subject": {"id": b.subject_id or 0, "name": b.display_subject},
         "page_count": b.page_count, "uploaded": _iso(b.uploaded),
         "scope": b.scope, "source": b.source, "status": b.status,
         "class_name": b.class_name, "board": b.board,
         "can_edit": manage, "can_delete": manage,
         "file_url": reverse("api_teacher_book_file", args=[b.pk])}
    if hasattr(b, "nq"):
        d["n_questions"] = b.nq
    if hasattr(b, "nc"):
        d["n_chapters"] = b.nc
    return d


def job_brief(j):
    return {"id": j.pk, "book": {"id": j.book_id, "title": j.book.title}, "status": j.status,
            "percent": j.percent, "done": j.done_steps, "total": j.total_steps,
            "message": j.message, "created": _iso(j.created)}


@teacher_api("GET")
def dashboard(request):
    """views.dashboard ke wahi numbers (access.*_for se), sath mein chal rahe jobs aur aaj ki baqi had."""
    u = request.user
    qs = access.questions_for(u)
    running = [services_refresh(j) for j in
               access.jobs_for(u).filter(status__in=[GenerationJob.QUEUED, GenerationJob.RUNNING])
               .select_related("book")[:20]]
    running = [j for j in running if j.is_active]            # purani atki hui job ab 'failed' ho chuki
    recent = access.papers_for(u).select_related("subject")[:5]
    return _ok(
        books=access.books_for(u).count(),
        chapters=access.chapters_for(u).count(),
        questions=qs.count(),
        approved=qs.filter(approved=True).count(),
        pending=qs.filter(approved=False).count(),
        papers=access.papers_for(u).count(),
        running_jobs=[job_brief(j) for j in running],
        jobs_left=web._jobs_left(u),                          # None = koi had nahi
        max_jobs_per_day=billing.jobs_per_day(access.school_of(u)),
        presets=presets.all_presets(access.school_of(u)),                          # Monthly Test / Mid Term / Final Exam
        last_settings=lastsettings.generate_defaults(u),       # pichli dafa ki tadad/number/zaban/mushkil ({} = koi nahi)
        recent_papers=[{"id": p.pk, "title": p.title, "subject": p.subject.name,
                        "class_name": p.class_name, "created": _iso(p.created)} for p in recent],
    )


def services_refresh(job):
    from . import services
    return services.refresh_job_state(job)


@teacher_api("GET", "POST")
def subjects(request):
    if request.method == "POST":                              # web ki tarah: har member subject bana sakta hai
        form = SubjectForm(_data(request))
        if not form.is_valid():
            raise _form_error(form)
        s = form.save(commit=False)
        s.owner = request.user
        s.save()
        return _ok(201, subject=subject_json(s))
    items = access.subjects_for(request.user).annotate(n=Count("question"))
    return _ok(subjects=[subject_json(s) for s in items])


@teacher_api("DELETE")
def subject_detail(request, pk):
    _need_admin(request)
    _obj(access.subjects_for(request.user), pk, "Subject nahi mila.").delete()
    return _ok(message="Subject hata diya gaya.")


@teacher_api("GET", "POST")
def books(request):
    u = request.user
    if request.method == "POST":
        # Web jaisa: admin ki upload 'School' book, teacher ki 'Meri' book. Global sirf web se.
        _throttle(request, "upload", u.pk)
        form = BookForm(request.POST, request.FILES, user=u)
        if not form.is_valid():
            raise _form_error(form)
        limit_msg = billing.check_add_book(access.school_of(u))
        if limit_msg:
            raise ApiError(limit_msg, 403, code="plan_limit")
        b = form.save(commit=False)
        b.owner, b.scope = u, scans.default_scope(u)
        b.page_count = form.page_count
        b.save()
        b = access.books_for(u).select_related("subject", "owner").annotate(
            **_book_counts(u)).get(pk=b.pk)
        return _ok(201, book=book_json(b, u))

    visible = access.books_for(u).exclude(status=Book.DRAFT, scope__in=[Book.SCHOOL, Book.PERSONAL])  # adhoori scan draft yahan nahi
    tab_counts = {s: visible.filter(scope=s).count() for s, _ in Book.SCOPES}
    scope = (request.GET.get("scope") or "").strip()          # khali = sab (purani app)
    if scope:
        if scope not in tab_counts:
            raise ApiError("Scope galat hai.", 400)
        visible = visible.filter(scope=scope)
    filters = {
        "classes": sorted(set(visible.exclude(class_name="").values_list("class_name", flat=True)), key=str.lower),
        "subjects": sorted({a or b for a, b in visible.values_list("subject__name", "subject_name") if a or b},
                           key=str.lower),
    }

    qs = visible.select_related("subject", "owner").annotate(**_book_counts(u)).order_by("-uploaded", "-id")
    sid = (request.GET.get("subject") or "").strip()
    if sid:
        if not sid.isdigit():
            raise ApiError("Subject galat hai.", 400)
        qs = qs.filter(subject_id=int(sid))
    name = (request.GET.get("subject_name") or "").strip()    # global book ka subject sirf naam se hota hai
    if name:
        qs = qs.filter(Q(subject__name__iexact=name) | Q(subject__isnull=True, subject_name__iexact=name))
    cls = (request.GET.get("class") or "").strip()
    if cls:
        qs = qs.filter(class_name=cls)
    term = (request.GET.get("q") or "").strip()
    if term:
        qs = qs.filter(title__icontains=term)
    page = Paginator(qs, web.LIST_PER_PAGE).get_page(request.GET.get("page"))
    return _ok(books=[book_json(b, u) for b in page.object_list], page=page.number,
               pages=page.paginator.num_pages, total=page.paginator.count, per_page=web.LIST_PER_PAGE,
               filters=filters, tab_counts=tab_counts)


@teacher_api("GET", "DELETE")
def book_detail(request, pk):
    u = request.user
    if request.method == "DELETE":
        book = _managed_book(request, pk)
        if book.scope == Book.GLOBAL and library.is_busy(book):
            raise ApiError(library.MSG_BUSY, 409, code="active_jobs")
        scans.delete_book_files(book)  # PDF aur scan pages ki images
        book.delete()                  # is book ke sawal bank mein rehte hain (web jaisa)
        return _ok(message="Book hata di gayi.")
    book = _obj(access.books_for(u).select_related("subject").annotate(
        **_book_counts(u)), pk, "Book nahi mili.")
    d = book_json(book, u)
    d["n_approved"] = access.questions_for(u).filter(book=book, approved=True).count()
    d["n_pending"] = access.editable_questions(u).filter(book=book, approved=False).count()
    d["jobs"] = [job_brief(services_refresh(j)) for j in access.jobs_for(u).filter(book=book).select_related("book")[:5]]
    return _ok(book=d, jobs_left=web._jobs_left(u), max_jobs_per_day=billing.jobs_per_day(access.school_of(u)))


def _iter_part(fh, start, length, chunk=64 * 1024):
    try:
        fh.seek(start)
        left = length
        while left > 0:
            data = fh.read(min(chunk, left))
            if not data:
                break
            left -= len(data)
            yield data
    finally:
        fh.close()


def _parse_range(header, size):
    """'bytes=a-b' / 'bytes=a-' / 'bytes=-n' -> (start, end) (end shamil). Sirf ek range; galat ho to None."""
    if not header.startswith("bytes=") or "," in header or size <= 0:
        return None
    a, _, b = header[6:].strip().partition("-")
    try:
        if a == "":                                  # aakhri n bytes
            n = int(b)
            if n <= 0:
                return None
            return max(0, size - n), size - 1
        start = int(a)
        end = int(b) if b else size - 1
    except ValueError:
        return None
    end = min(end, size - 1)
    if start < 0 or start > end:
        return None
    return start, end


@teacher_api("GET")
def book_file(request, pk):
    """Book ki PDF (sirf apne school ki), Range support ke sath taake bari file tootay to wahin se jaari ho."""
    book = _obj(access.books_for(request.user), pk, "Book nahi mili.")
    try:
        fh = book.file.open("rb")
        size = book.file.size
    except (FileNotFoundError, ValueError, OSError):
        raise Http404("File nahi mili.")
    name = (slugify(book.title) or "book") + ".pdf"
    rng = request.META.get("HTTP_RANGE", "").strip()
    if rng:
        got = _parse_range(rng, size)
        if got is None:
            fh.close()
            resp = _err("Range galat hai.", 416)
            resp["Content-Range"] = f"bytes */{size}"
            return resp
        start, end = got
        resp = StreamingHttpResponse(_iter_part(fh, start, end - start + 1), status=206, content_type="application/pdf")
        resp["Content-Range"] = f"bytes {start}-{end}/{size}"
        resp["Content-Length"] = str(end - start + 1)
    else:
        resp = FileResponse(fh, content_type="application/pdf")
        resp["Content-Length"] = str(size)
    resp["Accept-Ranges"] = "bytes"
    resp["Content-Disposition"] = f'inline; filename="{name}"'
    resp["Cache-Control"] = "private, no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ================================================================ Book Library Step 5: scan pages
# Asli kaam quiz/scans.py mein (web ke saath ek hi). Yahan sirf token, rate limit aur JSON lifafa.
def _scan_reply(result):
    payload, status = result
    return _ok(status, **payload)


def _scan_call(fn, *args):
    try:
        return _scan_reply(fn(*args))
    except scans.ScanError as e:
        raise ApiError(e.message, e.status, code=e.code, **e.extra)


def _scan_url(pk):
    return lambda number: reverse("api_teacher_scan_page_image", args=[pk, number])


@teacher_api("GET", "POST")
def scan_books(request):
    """GET: meri adhoori scan books. POST: nayi draft scan book (title, subject ya subject_name, class_name, board, scope)."""
    if request.method == "POST":
        _throttle(request, "scan_book", request.user.pk)
        return _scan_call(scans.create_from_data, request.user, _data(request))
    return _scan_call(lambda user: (scans.drafts_payload(user), 200), request.user)


@teacher_api("GET", "POST")
def scan_pages(request, pk):
    """GET: pages ki list. POST: ek page upload (multipart: image, optional number)."""
    if request.method == "POST":
        _throttle(request, "scan_page", request.user.pk)
        return _scan_call(scans.upload_page, request.user, pk, request.FILES, request.POST, _scan_url(pk))
    return _scan_call(lambda user, pk_, url: (scans.pages_payload(user, pk_, url), 200),
                      request.user, pk, _scan_url(pk))


@teacher_api("POST", "DELETE")
def scan_page(request, pk, number):
    """POST: page badlo (multipart: image). DELETE: page hatao (baqi pages ke number 1..N rehte hain)."""
    if request.method == "DELETE":
        return _scan_call(scans.delete_from_request, request.user, pk, number)
    _throttle(request, "scan_page", request.user.pk)
    return _scan_call(scans.replace_from_request, request.user, pk, number, request.FILES, _scan_url(pk))


@teacher_api("POST")
def scan_reorder(request, pk):
    """Body JSON: {"order": [3, 1, 2]} (maujooda page numbers ki nayi tarteeb)."""
    return _scan_call(scans.reorder_from_data, request.user, pk, _data(request).get("order"), _scan_url(pk))


@teacher_api("POST")
def scan_finish(request, pk):
    return _scan_call(scans.finish_from_request, request.user, pk)


@teacher_api("GET")
def scan_page_image(request, pk, number):
    try:
        return scans.serve_image(request, request.user, pk, number)
    except scans.ScanError as e:
        raise ApiError(e.message, e.status, code=e.code)


# ================================================================ Phase T5: chapters
MAX_CHAPTERS = 300


def chapter_json(c):
    return {"id": c.pk, "title": c.title, "start_page": c.start_page, "end_page": c.end_page,
            "page_count": c.page_count, "order": c.order}


def _book_for(request, pk):
    return _obj(access.books_for(request.user), pk, "Book nahi mili.")


def _chapters_reply(book, _status=200, **extra):
    return _ok(_status, book={"id": book.pk, "title": book.title, "page_count": book.page_count},
               chapters=[chapter_json(c) for c in book.chapters.all()], **extra)


def _read_chapter(request, book, exclude_pk=None):
    """views._read_chapter_post ke wahi rules (pages ki hadd, start<=end, overlap), JSON body ke liye."""
    data = _data(request)
    shim = SimpleNamespace(POST={k: "" if data.get(k) is None else str(data.get(k))
                                 for k in ("title", "start_page", "end_page")})
    title, start, end, err = web._read_chapter_post(shim, book, exclude_pk)
    if err:
        raise ApiError(err, 400)
    return title, start, end


@teacher_api("GET", "POST")
def chapters(request, pk):
    book = _book_for(request, pk)
    if request.method == "POST":
        access.require_manage_book(request.user, book)
        title, start, end = _read_chapter(request, book)
        Chapter.objects.create(book=book, title=title, start_page=start, end_page=end)
        web._renumber_chapters(book)
        return _chapters_reply(book, 201)
    return _chapters_reply(book)


@teacher_api("PUT", "DELETE")
def chapter_detail(request, pk, cid):
    book = _managed_book(request, pk)
    ch = _obj(book.chapters, cid, "Chapter nahi mila.")
    if request.method == "DELETE":
        ch.delete()
    else:
        title, start, end = _read_chapter(request, book, exclude_pk=ch.pk)
        ch.title, ch.start_page, ch.end_page = title, start, end
        ch.save()
    web._renumber_chapters(book)
    return _chapters_reply(book)


@teacher_api("POST")
def chapters_detect(request, pk):
    """Auto-detect: sirf PREVIEW (kuch save nahi hota). Save ke liye chapters/replace/ bulayein."""
    book = _managed_book(request, pk)
    data = _data(request)
    try:
        first = int(data.get("first_page", 1) or 1)
    except (TypeError, ValueError):
        first = 1
    first = min(max(first, 1), max(book.page_count, 1))
    found, source = services.detect_chapters(book, first, request.user)
    if not found:
        return _ok(chapters=[], source="", first_page=first,
                   message="Chapters khud nahi mile. 'Chapter add karein' se khud likh lein.")
    if source == "outline":
        msg = f"{len(found)} chapters PDF ke bookmarks se mil gaye. Ek dafa check kar lein."
    else:
        msg = (f"{len(found)} chapters AI ne fehrist se nikale. Page numbers zaroor check karein "
               "(zarurat ho to 'fehrist ka pehla page' badal kar dobara try karein).")
    items = [{"title": str(c["title"])[:200], "start_page": int(c["start"]), "end_page": int(c["end"])} for c in found]
    return _ok(chapters=items, source=source, first_page=first, message=msg)


def _clean_chapter_list(raw, page_count):
    """Teacher ki confirm ki hui list ki jaanch: har chapter theek, aapas mein overlap nahi."""
    if not isinstance(raw, list) or not raw:
        raise ApiError("Kam az kam ek chapter chahiye.", 400)
    if len(raw) > MAX_CHAPTERS:
        raise ApiError(f"Ek kitab mein {MAX_CHAPTERS} se zyada chapters nahi ho sakte.", 400)
    items = []
    for n, c in enumerate(raw, 1):
        if not isinstance(c, dict):
            raise ApiError(f"Chapter {n}: maloomat theek nahi.", 400)
        title = str(c.get("title") or "").strip()[:200]
        try:
            start, end = int(c.get("start_page")), int(c.get("end_page"))
        except (TypeError, ValueError):
            raise ApiError(f"Chapter {n}: page numbers sahi likhein.", 400)
        if not title:
            raise ApiError(f"Chapter {n}: naam likhein.", 400)
        if start < 1 or end > page_count:
            raise ApiError(f"Chapter \"{title}\": pages 1 se {page_count} ke darmiyan hone chahiye.", 400)
        if start > end:
            raise ApiError(f"Chapter \"{title}\": shuru ka page aakhri page se bara nahi ho sakta.", 400)
        items.append((title, start, end))
    items.sort(key=lambda t: (t[1], t[2]))
    for (t1, s1, e1), (t2, s2, e2) in zip(items, items[1:]):
        if s2 <= e1:
            raise ApiError(f"\"{t1}\" (pages {s1}-{e1}) aur \"{t2}\" (pages {s2}-{e2}) ke pages takra rahe hain.", 400)
    return items


@teacher_api("POST")
def chapters_replace(request, pk):
    """Preview (ya khud theek ki hui) list se kitab ke SAB chapters badal do (web ke detect jaisa:
    purane chapters hat jate hain; un se jude sawal ka chapter khali ho jata hai, sawal rehte hain)."""
    book = _managed_book(request, pk)
    items = _clean_chapter_list(_data(request).get("chapters"), book.page_count)
    with transaction.atomic():
        book.chapters.all().delete()
        Chapter.objects.bulk_create([
            Chapter(book=book, title=t, start_page=s, end_page=e, order=i) for i, (t, s, e) in enumerate(items, 1)])
    return _chapters_reply(book)


# ================================================================ Phase T6-A: generate + jobs
_QUOTA_LOCK = threading.Lock()       # roz ki had ki jaanch aur job banana ek saath (double tap se do job na banen)
JOB_DEDUP_SECONDS = 60               # wahi request 60 second mein dobara aaye to wahi job wapas
JOBS_PER_PAGE = 20

GEN_LABELS = {
    "n_mcq": "MCQ ki tadad", "marks_mcq": "MCQ ke number", "n_short": "Short sawal ki tadad",
    "marks_short": "Short sawal ke number", "n_long": "Long sawal ki tadad", "marks_long": "Long sawal ke number",
    "language": "Zaban", "difficulty": "Mushkil", "scope": "Kitab ka hissa", "chapters": "Chapters",
    "page_from": "Page (se)", "page_to": "Page (tak)",
}


def _generate_error(form):
    """GenerateForm ki pehli galti saaf Roman Urdu mein (Django ke English messages ki jagah)."""
    fields = {k: [str(m) for m in v] for k, v in form.errors.items()}
    for field, errs in form.errors.as_data().items():
        for e in errs:
            label = GEN_LABELS.get(field)
            code = getattr(e, "code", None)
            params = getattr(e, "params", None) or {}
            if label and code == "min_value":
                msg = f"{label} {params.get('limit_value', 0)} ya is se zyada honi chahiye."
            elif label and code == "invalid":
                msg = f"{label} sahi number mein likhein."
            elif label and code == "required":
                msg = f"{label} chunein."
            elif label and code in ("invalid_choice", "invalid_pk_value", "invalid_list"):
                msg = f"{label}: galat intikhab. Dobara chunein."
            else:
                msg = e.messages[0]
            return ApiError(msg, 400, fields=fields)
    return ApiError("Maloomat theek nahi.", 400, fields=fields)


def job_json(j, detail=False):
    made = getattr(j, "n_made", None)
    if made is None:
        made = j.questions.count()
    d = {
        "id": j.pk, "book": {"id": j.book_id, "title": j.book.title},
        "status": j.status, "active": j.is_active, "percent": j.percent,
        "done": j.done_steps, "total": j.total_steps,
        "message": services._scrub(j.message or ""),          # key kabhi nahi
        "made": made,
        "can_start": j.status in (GenerationJob.QUEUED, GenerationJob.FAILED, GenerationJob.CANCELLED),
        "can_cancel": j.is_active,
        "can_review": made > 0,
        "quick": bool((j.params or {}).get("quick") or (j.params or {}).get("make_paper")),
        "created": _iso(j.created), "started": _iso(j.started), "finished": _iso(j.finished),
    }
    if detail:
        p = j.params or {}
        d["params"] = {
            "counts": p.get("counts", {}), "marks": p.get("marks", {}),
            "total_questions": p.get("total_questions", 0), "total_marks": p.get("total_marks", 0),
            "total_pages": p.get("total_pages", 0), "scope": p.get("scope", ""),
            "make_paper": bool(p.get("make_paper")),
            "language": p.get("language", ""), "difficulty": p.get("difficulty", ""),
            "ranges": [{"title": r.get("title", ""), "start": r.get("start"), "end": r.get("end")}
                       for r in p.get("ranges", [])],
        }
        d["n_pending"] = j.questions.filter(approved=False).count()
        d["owner"] = j.owner.get_username()
    return d


def _job_qs(user):
    return access.jobs_for(user).select_related("book", "owner")


@teacher_api("POST")
def book_generate(request, pk):
    """Kitab se sawal banao: GenerateForm ke wahi rules, roz ki had, phir job ban kar foran shuru."""
    book = _book_for(request, pk)
    block = scans.generate_block_reason(book)
    if block:
        raise ApiError(block, 409, code="book_not_ready")
    _throttle(request, "generate", request.user.pk)
    data = dict(_data(request))
    for key, default in (("language", "same"), ("difficulty", "mixed"), ("scope", "whole")):
        if not data.get(key):
            data[key] = default
    u = request.user
    form = GenerateForm(data, book=book)
    with _QUOTA_LOCK:
        if web._jobs_left(u) == 0:
            raise ApiError(f"Aaj ki had poori ho gayi: ek din mein {billing.jobs_per_day(access.school_of(u))} sawal banane ki requests "
                           "ho sakti hain. Kal dobara koshish karein.", 429, code="daily_limit", jobs_left=0)
        if not form.is_valid():
            raise _generate_error(form)
        key_msg = services.key_problem(access.school_of(u), u)
        if key_msg:
            raise ApiError(key_msg, 503, code="no_ai_key")
        quota_msg = billing.check_generate(access.school_of(u), form.params.get("total_questions", 0))
        if quota_msg:
            raise ApiError(quota_msg, 429, code="quota_exceeded",
                           questions_left=billing.questions_left(access.school_of(u)))
        if data.get("make_paper") in (True, "1", 1, "true"):
            form.params["make_paper"] = True              # app ka Paper wizard: baad mein ek tap se paper
        since = timezone.now() - timedelta(seconds=JOB_DEDUP_SECONDS)
        for j in GenerationJob.objects.filter(owner=u, book=book, created__gte=since, status__in=[
                GenerationJob.QUEUED, GenerationJob.RUNNING]).select_related("book", "owner"):
            if j.params == form.params:                    # wahi request dobara (double tap): nayi job nahi
                return _ok(200, job=job_json(j, detail=True), started=True, duplicate=True, jobs_left=web._jobs_left(u))
        job = GenerationJob.objects.create(owner=u, book=book, params=form.params, status=GenerationJob.QUEUED)
    started = services.start_job(job.pk)
    job = _job_qs(u).get(pk=job.pk)
    return _ok(201, job=job_json(job, detail=True), started=bool(started), duplicate=False, jobs_left=web._jobs_left(u))


@teacher_api("GET", "POST")
def quick_paper(request):
    """Quick Paper. GET: kitabein aur defaults. POST {book, total_marks, language, difficulty}: sawal banana shuru."""
    u = request.user
    if request.method == "GET":
        form = QuickPaperForm(user=u)
        books = [{"id": b.pk, "title": b.title, "subject": b.display_subject, "pages": b.page_count}
                 for b in form.fields["book"].queryset]
        return _ok(books=books, presets=list(quick.PRESETS), min_marks=quick.MIN_MARKS, max_marks=quick.MAX_MARKS,
                   defaults={k: form.initial[k] for k in ("total_marks", "language", "difficulty")},
                   jobs_left=web._jobs_left(u))
    _throttle(request, "generate", u.pk)
    data = dict(_data(request))
    for key, default in (("language", "same"), ("difficulty", "mixed")):
        if not data.get(key):
            data[key] = default
    form = QuickPaperForm(data, user=u)
    with _QUOTA_LOCK:
        if web._jobs_left(u) == 0:
            raise ApiError(f"Aaj ki had poori ho gayi: ek din mein {billing.jobs_per_day(access.school_of(u))} sawal banane ki requests "
                           "ho sakti hain. Kal dobara koshish karein.", 429, code="daily_limit", jobs_left=0)
        if not form.is_valid():
            raise _form_error(form)
        key_msg = services.key_problem(access.school_of(u), u)
        if key_msg:
            raise ApiError(key_msg, 503, code="no_ai_key")
        quota_msg = billing.check_generate(access.school_of(u), form.params.get("total_questions", 0))
        if quota_msg:
            raise ApiError(quota_msg, 429, code="quota_exceeded",
                           questions_left=billing.questions_left(access.school_of(u)))
        book = form.cleaned_data["book"]
        since = timezone.now() - timedelta(seconds=JOB_DEDUP_SECONDS)
        for j in GenerationJob.objects.filter(owner=u, book=book, created__gte=since, status__in=[
                GenerationJob.QUEUED, GenerationJob.RUNNING]).select_related("book", "owner"):
            if j.params == form.params:
                return _ok(200, job=job_json(j, detail=True), started=True, duplicate=True)
        job = GenerationJob.objects.create(owner=u, book=book, params=form.params, status=GenerationJob.QUEUED)
    started = services.start_job(job.pk)
    job = _job_qs(u).get(pk=job.pk)
    return _ok(201, job=job_json(job, detail=True), started=bool(started), duplicate=False)


@teacher_api("POST")
def quick_finish(request, pk):
    """Quick Paper ki request se ek tap mein paper (baqi sawal manzoor ho jate hain)."""
    job = _obj(_job_qs(request.user), pk, "Request nahi mili.")
    if not ((job.params or {}).get("quick") or (job.params or {}).get("make_paper")):
        raise ApiError("Yeh Quick Paper ki request nahi hai.", 400, code="not_quick")
    if job.is_active:
        raise ApiError("Abhi sawal ban rahe hain. Mukammal hone dein.", 409, code="job_active")
    paper, created = quick.finish(job, request.user)
    if paper is None:
        raise ApiError("Abhi koi sawal nahi bana. Dobara koshish karein.", 400, code="no_questions")
    return _paper_reply(request, paper.pk, 201 if created else 200)


@teacher_api("GET")
def jobs(request):
    """Meri jobs (admin: school ki sab). ?book=&active=1&status=&page="""
    u = request.user
    qs = _job_qs(u).annotate(n_made=Count("questions", distinct=True)).order_by("-created", "-id")
    bid = (request.GET.get("book") or "").strip()
    if bid:
        if not bid.isdigit():
            raise ApiError("Book galat hai.", 400)
        qs = qs.filter(book_id=int(bid))
    if request.GET.get("active") == "1":
        qs = qs.filter(status__in=[GenerationJob.QUEUED, GenerationJob.RUNNING])
    status = (request.GET.get("status") or "").strip()
    if status:
        if status not in dict(GenerationJob.STATUS):
            raise ApiError("Status galat hai.", 400)
        qs = qs.filter(status=status)
    page = Paginator(qs, JOBS_PER_PAGE).get_page(request.GET.get("page"))
    items = [job_json(services.refresh_job_state(j)) for j in page.object_list]
    return _ok(jobs=items, page=page.number, pages=page.paginator.num_pages, total=page.paginator.count,
               jobs_left=web._jobs_left(u), max_jobs_per_day=billing.jobs_per_day(access.school_of(u)))


def _my_job(request, pk):
    """Job (apni, admin ke liye school ki), purani atki hui 'running' ho to failed karke."""
    return services.refresh_job_state(_obj(_job_qs(request.user), pk, "Request nahi mili."))


@teacher_api("GET")
def job_detail(request, pk):
    return _ok(job=job_json(_my_job(request, pk), detail=True), jobs_left=web._jobs_left(request.user))


@teacher_api("GET")
def job_status(request, pk):
    """Progress bar ke liye halka jawab (app har 3 second poochti hai)."""
    j = _my_job(request, pk)
    d = job_json(j)
    return _ok(status=d["status"], active=d["active"], percent=d["percent"], done=d["done"], total=d["total"],
               message=d["message"], made=d["made"], can_start=d["can_start"], can_cancel=d["can_cancel"],
               can_review=d["can_review"])


@teacher_api("POST")
def job_start(request, pk):
    """Start ya Retry (roz ki had nahi ghatti: job pehle ban chuki hai)."""
    job = _my_job(request, pk)                         # server restart se atki job pehle failed hoti hai
    if not services.start_job(job.pk):
        raise ApiError("Yeh kaam abhi shuru nahi ho sakta (pehle se chal raha hai ya mukammal hai).", 409)
    return _ok(job=job_json(_job_qs(request.user).get(pk=job.pk), detail=True))


@teacher_api("POST")
def job_cancel(request, pk):
    job = _my_job(request, pk)
    if job.status == GenerationJob.QUEUED:
        GenerationJob.objects.filter(pk=job.pk, status=GenerationJob.QUEUED).update(
            status=GenerationJob.CANCELLED, finished=timezone.now(), message="Kaam shuru hone se pehle cancel kiya.")
    elif job.status == GenerationJob.RUNNING:
        GenerationJob.objects.filter(pk=job.pk).update(cancel_requested=True, message="Radd ho raha hai, ek lamha...")
    else:
        raise ApiError("Yeh kaam ab cancel nahi ho sakta (pehle hi khatam ho chuka hai).", 409)
    return _ok(job=job_json(_job_qs(request.user).get(pk=job.pk), detail=True))


# ================================================================ Phase T7: review
REVIEW_PER_PAGE = web.REVIEW_PER_PAGE
MSG_CONFIRM = "Pehle tasdeeq (confirm) zaroori hai."


def question_json(q, user, is_admin):
    chapter = q.chapter if q.chapter_id else None
    return {
        "id": q.pk, "qtype": q.qtype, "text": q.text,
        "subject": {"id": q.subject_id, "name": q.subject.name},
        "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d} if q.qtype == Question.MCQ else {},
        "correct": q.correct, "answer_note": q.answer_note, "marks": q.marks, "difficulty": q.difficulty,
        "approved": q.approved, "source_pages": q.source_pages,
        "chapter": {"id": chapter.pk, "title": chapter.title} if chapter else None,
        "book_id": q.book_id, "job_id": q.generation_id,
        "owner": q.owner.get_username(),
        "can_edit": is_admin or q.owner_id == user.pk,          # access.editable_questions ka wahi usool
    }


def _id_param(value, label):
    value = str(value or "").strip()
    if not value:
        return None
    if not value.isdigit():
        raise ApiError(f"{label} galat hai.", 400)
    return int(value)


def _review_scope(request, job_id, book_id):
    """(job, book, queryset): views._review_scope jaisa. Job: apni (admin: school ki). Book: sirf editable sawal."""
    u = request.user
    if job_id:
        job = _obj(_job_qs(u), job_id, "Request nahi mili.")
        return job, job.book, Question.objects.filter(generation=job)
    if book_id:
        book = _obj(access.books_for(u), book_id, "Book nahi mili.")
        return None, book, access.editable_questions(u).filter(book=book)
    raise ApiError("Request ya kitab batayein.", 400)


@teacher_api("GET")
def review(request):
    """?job= (ya ?book=) &status=pending|approved|all &type=MCQ|SHORT|LONG &chapter=ID|none &page="""
    g = request.GET
    job, book, base = _review_scope(request, _id_param(g.get("job"), "Job"), _id_param(g.get("book"), "Book"))
    status = (g.get("status") or "pending").strip()
    if status not in ("pending", "approved", "all"):
        raise ApiError("Status galat hai.", 400)
    qtype, chap = (g.get("type") or "").strip(), (g.get("chapter") or "").strip()
    if qtype and qtype not in ("MCQ", "SHORT", "LONG"):
        raise ApiError("Sawal ki qisam galat hai.", 400)
    qs = base.select_related("chapter", "owner", "subject")
    if status == "pending":
        qs = qs.filter(approved=False)
    elif status == "approved":
        qs = qs.filter(approved=True)
    if qtype:
        qs = qs.filter(qtype=qtype)
    if chap == "none":
        qs = qs.filter(chapter__isnull=True)
    elif chap:
        if not chap.isdigit():
            raise ApiError("Chapter galat hai.", 400)
        qs = qs.filter(chapter_id=int(chap))
    qs = qs.annotate(rank=web.TYPE_RANK).order_by(F("chapter__order").asc(nulls_last=True), "chapter_id", "rank", "id")
    page = Paginator(qs, REVIEW_PER_PAGE).get_page(g.get("page"))
    approved = base.filter(approved=True)
    u, adm = request.user, request.is_school_admin
    return _ok(
        questions=[question_json(q, u, adm) for q in page.object_list],
        page=page.number, pages=page.paginator.num_pages, total=page.paginator.count,
        n_pending=base.filter(approved=False).count(), n_approved=approved.count(),
        approved_marks=approved.aggregate(m=Sum("marks"))["m"] or 0,
        target_marks=(job.params or {}).get("total_marks") if job else None,
        job=job_brief(job) if job else None,
        book={"id": book.pk, "title": book.title},
        chapters=[{"id": c.pk, "title": c.title} for c in book.chapters.all()],
    )


def _my_question(request, pk):
    return _obj(access.editable_questions(request.user).select_related("chapter", "owner", "subject"), pk,
                "Sawal nahi mila (ya aap isay badal nahi sakte).")


def _qreply(request, q, _status=200, **extra):
    return _ok(_status, question=question_json(q, request.user, request.is_school_admin), **extra)


@teacher_api("GET", "PUT", "DELETE")
def question_detail(request, pk):
    """GET: school ka koi bhi sawal dekho. PUT/DELETE: sirf apna (admin: sab)."""
    if request.method == "GET":
        q = _obj(access.questions_for(request.user).select_related("chapter", "owner", "subject"), pk, "Sawal nahi mila.")
        return _qreply(request, q)
    q = _my_question(request, pk)
    if request.method == "DELETE":
        q.delete()
        return _ok(deleted=True)
    data = _data(request)
    if data.get("bank") is True:                                 # question bank ka form: web ke QuestionForm ke rules
        form = QuestionForm(_bank_data(data, q), instance=q, user=request.user)
        if not form.is_valid():
            raise _edit_error(form)
        obj = form.save(commit=False)
        _finish_bank(obj, data)
        obj.save()
        return _qreply(request, _my_question(request, pk))
    form = ReviewEditForm(_edit_data(q, data), instance=q)
    level = str(data.get("difficulty") or q.difficulty).strip().upper()
    if level not in ("E", "M", "H"):
        raise ApiError("Mushkil Easy/Medium/Hard mein se chunein.", 400)
    if not form.is_valid():
        raise _edit_error(form)
    obj = form.save(commit=False)
    obj.difficulty = level
    if data.get("approve") is True:
        obj.approved = True
    obj.save()
    return _qreply(request, _my_question(request, pk))


_EDIT_FIELDS = ("text", "option_a", "option_b", "option_c", "option_d", "correct", "answer_note", "marks")
EDIT_LABELS = {"subject": "Subject", "qtype": "Sawal ki qisam", "difficulty": "Mushkil", "text": "Sawal", "option_a": "Option A", "option_b": "Option B", "option_c": "Option C",
               "option_d": "Option D", "correct": "Sahi jawab", "answer_note": "Jawab / key points", "marks": "Number"}


def _edit_data(q, data):
    """Bheje hue fields ko maujooda sawal par chadhao (jo na aaye wo badalta nahi; ModelForm khali na kare)."""
    merged = {f: getattr(q, f) for f in _EDIT_FIELDS}
    opts = data.get("options")
    if isinstance(opts, dict):                                  # {"A": ..., "B": ...} bhi chalta hai
        for k in "ABCD":
            if k in opts:
                merged[f"option_{k.lower()}"] = opts[k]
    for f in _EDIT_FIELDS:
        if f in data and data[f] is not None:
            merged[f] = data[f]
    merged = {k: str(v) for k, v in merged.items()}
    merged["correct"] = merged["correct"].strip().upper()
    return merged


def _edit_error(form):
    fields = {k: [str(m) for m in v] for k, v in form.errors.items()}
    for field, errs in form.errors.as_data().items():
        label = EDIT_LABELS.get(field)
        for e in errs:
            code = getattr(e, "code", None)
            if label and code == "required":
                msg = f"{label} likhein."
            elif label and code in ("invalid", "invalid_choice"):
                msg = f"{label} sahi likhein."
            elif label and code == "max_length":
                msg = f"{label} bohat lamba hai."
            else:
                msg = e.messages[0]
            return ApiError(msg, 400, fields=fields)
    return ApiError("Maloomat theek nahi.", 400, fields=fields)


@teacher_api("POST")
def question_approve(request, pk):
    q = _my_question(request, pk)
    want = _data(request).get("approved", True)             # {"approved": false} = approve wapas lena
    if not isinstance(want, bool):
        want = True
    if q.approved != want:
        q.approved = want
        q.save(update_fields=["approved"])
    return _qreply(request, q)


@teacher_api("POST")
def question_regenerate(request, pk):
    """Ek sawal ki jagah naya (AI): web jaisa, naya sawal pending (approve nahi) hota hai."""
    q = _my_question(request, pk)
    _throttle(request, "regenerate", request.user.pk)
    try:
        services.regenerate_question(q)
    except services.AIError as e:
        log.warning("api regenerate question %s failed: %s", pk, services._scrub(e))
        raise ApiError(f"Naya sawal nahi ban saka: {services.explain(e, request.user)}", 502, code="ai_error")
    except Exception:
        log.exception("api regenerate question %s crashed", pk)
        raise ApiError("Naya sawal nahi ban saka, dobara koshish karein.", 502, code="ai_error")
    return _qreply(request, _my_question(request, pk))


@teacher_api("POST")
def review_bulk(request):
    """{job|book, action: approve_all|approve_chapter|delete_pending, chapter, confirm:true}"""
    data = _data(request)
    job, book, base = _review_scope(request, _id_param(data.get("job"), "Job"), _id_param(data.get("book"), "Book"))
    action = data.get("action")
    pending = base.filter(approved=False)
    if action == "approve_all":
        if data.get("confirm") is not True:
            raise ApiError(MSG_CONFIRM, 400, code="confirm_needed")
        n = pending.update(approved=True)
    elif action == "approve_chapter":
        cid = str(data.get("chapter") or "")
        if cid == "none":
            part = pending.filter(chapter__isnull=True)
        elif cid.isdigit():
            part = pending.filter(chapter_id=int(cid))
        else:
            raise ApiError("Chapter batayein.", 400)
        n = part.update(approved=True)
    elif action == "delete_pending":
        if data.get("confirm") is not True:
            raise ApiError(MSG_CONFIRM, 400, code="confirm_needed")
        n = pending.count()
        pending.delete()
    else:
        raise ApiError("Kaam samajh nahi aaya.", 400)
    return _ok(changed=n, n_pending=base.filter(approved=False).count(), n_approved=base.filter(approved=True).count())


@teacher_api("POST")
def book_approve_all(request, pk):
    book = _obj(access.books_for(request.user), pk, "Book nahi mili.")
    if _data(request).get("confirm") is not True:
        raise ApiError(MSG_CONFIRM, 400, code="confirm_needed")
    n = access.editable_questions(request.user).filter(book=book, approved=False).update(approved=True)
    return _ok(changed=n)


# ================================================================ Phase T8: question bank
_BANK_FIELDS = _EDIT_FIELDS + ("subject", "qtype", "difficulty")


def _bank_data(data, q=None):
    """QuestionForm ke liye data: naya sawal ho to defaults, edit ho to maujooda sawal par bheje hue fields chadhao."""
    if q is None:
        merged = {"marks": 1, "difficulty": "M"}
    else:
        merged = {f: getattr(q, f) for f in _BANK_FIELDS if f != "subject"}
        merged["subject"] = q.subject_id
    opts = data.get("options")
    if isinstance(opts, dict):
        for k in "ABCD":
            if k in opts:
                merged[f"option_{k.lower()}"] = opts[k]
    for f in _BANK_FIELDS:
        if f in data and data[f] is not None:
            merged[f] = data[f]
    out = {k: str(v) for k, v in merged.items()}
    for k in ("correct", "qtype", "difficulty"):
        if k in out:
            out[k] = out[k].strip().upper()
    if out.get("marks", "1").strip().lstrip("-").isdigit() and int(out["marks"]) < 1:
        out["marks"] = "0"                                      # neeche saaf message ke liye
    return out


def _finish_bank(obj, data):
    """Save se pehle: number 1+, MCQ ke ilawa options/sahi jawab khali, approved flag (agar bheja ho)."""
    if obj.marks < 1:
        raise ApiError("Number (marks) 1 ya zyada hone chahiye.", 400)
    if obj.qtype != Question.MCQ:
        obj.option_a = obj.option_b = obj.option_c = obj.option_d = obj.correct = ""
    if isinstance(data.get("approved"), bool):
        obj.approved = data["approved"]


@teacher_api("GET", "POST")
def questions(request):
    """GET: school ka question bank (sab dekh sakte hain). POST: khud sawal likhna.
    ?subject=&type=&level=&approved=1|0&book=&chapter=&q=&mine=1&page="""
    u = request.user
    if request.method == "POST":
        data = _data(request)
        if not access.subjects_for(u).exists():
            raise ApiError("Pehle ek subject banayein.", 400, code="no_subject")
        form = QuestionForm(_bank_data(data), user=u)
        if not form.is_valid():
            raise _edit_error(form)
        obj = form.save(commit=False)
        obj.owner = u
        _finish_bank(obj, data)
        obj.save()
        return _qreply(request, _my_question(request, obj.pk), 201)

    g = request.GET
    qs = access.questions_for(u).select_related("chapter", "owner", "subject")
    sid, bid, cid = _id_param(g.get("subject"), "Subject"), _id_param(g.get("book"), "Book"), _id_param(g.get("chapter"), "Chapter")
    if sid:
        qs = qs.filter(subject_id=sid)
    if bid:
        qs = qs.filter(book_id=bid)
    if cid:
        qs = qs.filter(chapter_id=cid)
    qtype = (g.get("type") or "").strip()
    if qtype:
        if qtype not in ("MCQ", "SHORT", "LONG"):
            raise ApiError("Sawal ki qisam galat hai.", 400)
        qs = qs.filter(qtype=qtype)
    level = (g.get("level") or "").strip().upper()
    if level:
        if level not in ("E", "M", "H"):
            raise ApiError("Mushkil Easy/Medium/Hard mein se chunein.", 400)
        qs = qs.filter(difficulty=level)
    appr = (g.get("approved") or "").strip()
    if appr:
        if appr not in ("0", "1"):
            raise ApiError("Manzoor ki qeemat galat hai.", 400)
        qs = qs.filter(approved=appr == "1")
    if g.get("mine") == "1":
        qs = qs.filter(owner=u)
    term = (g.get("q") or "").strip()[:100]
    if term:
        qs = qs.filter(text__icontains=term)
    page = Paginator(qs.order_by("-created", "-id"), web.LIST_PER_PAGE).get_page(g.get("page"))
    adm = request.is_school_admin
    return _ok(
        questions=[question_json(q, u, adm) for q in page.object_list],
        page=page.number, pages=page.paginator.num_pages, total=page.paginator.count,
        subjects=[{"id": s.pk, "name": s.name} for s in access.subjects_for(u)],
    )


# ---------- Excel / CSV import-export (Phase Q2) ----------
def _flag(data, key, default):
    v = data.get(key)
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on")


@teacher_api("GET")
def question_export(request):
    """?format=xlsx|csv (default xlsx) + wohi filters jo question bank list mein hain: subject, type, level, approved, mine, q."""
    try:
        return qbank.export_response(request.user, request.GET, qbank.pick_format(request.GET.get("format")))
    except ValueError as e:
        raise ApiError(str(e), 400)


@teacher_api("GET")
def question_import_template(request):
    """Sample file (xlsx ya csv) jis mein hidayat aur 3 namoone ke sawal hain."""
    try:
        return qbank.template_response(qbank.pick_format(request.GET.get("format")))
    except ValueError as e:
        raise ApiError(str(e), 400)


@teacher_api("POST")
def question_import(request):
    """multipart: file (.xlsx/.csv), subject (id, optional), dry_run=1 (sirf jaanch), approved=1, skip_duplicates=1.
    Sahi lines import hoti hain, ghalat lines errors mein row number ke saath aati hain."""
    u = request.user
    _throttle(request, "qimport", u.pk)
    f = request.FILES.get("file")
    if f is None:
        raise ApiError("File chunein (.xlsx ya .csv).", 400, code="no_file")
    data = _data(request)
    sid = _id_param(data.get("subject"), "Subject")
    subject = None
    if sid:
        subject = access.subjects_for(u).filter(pk=sid).first()
        if subject is None:
            raise ApiError("Subject nahi mila.", 404)
    try:
        report = qbank.run_import(
            u, f.name, f.read(qbank.max_import_bytes() + 1), default_subject=subject,
            approved=_flag(data, "approved", True), skip_duplicates=_flag(data, "skip_duplicates", True),
            dry_run=_flag(data, "dry_run", False))
    except qbank_io.ImportFileError as e:
        raise ApiError(str(e), 400, code="bad_file")
    return _ok(201 if report["imported"] else 200, **report)


@teacher_api("POST")
def past_paper_import(request):
    """multipart: file (PDF ya photo), subject (id), dry_run=1 (sirf dikhao, kuch save nahi), skip_duplicates=1,
    make_preset=1 (pattern se preset; sirf school admin), preset_name. Sawal manzoor nahi, review baqi mein jate hain."""
    u = request.user
    _throttle(request, "pastpaper", u.pk)
    data = _data(request)
    sid = _id_param(data.get("subject"), "Subject")
    if not sid:
        raise ApiError("Subject chunein.", 400, code="no_subject")
    subject = access.subjects_for(u).filter(pk=sid).first()
    if subject is None:
        raise ApiError("Subject nahi mila.", 404)
    key_msg = services.key_problem(access.school_of(u), u)
    if key_msg:
        raise ApiError(key_msg, 503, code="ai_error")
    try:
        report = pastpaper.run(
            u, request.FILES.get("file"), subject, dry_run=_flag(data, "dry_run", True),
            skip_duplicates=_flag(data, "skip_duplicates", True), make_preset=_flag(data, "make_preset", False),
            preset_name=(data.get("preset_name") or "").strip())
    except pastpaper.PastPaperError as e:
        raise ApiError(e.message, e.status, code=e.code)
    except services.AIError as e:
        log.warning("api past paper failed: %s", services._scrub(e))
        raise ApiError(f"Paper parha nahi ja saka: {services.explain(e, u)}", 502, code="ai_error")
    except Exception:
        log.exception("api past paper crashed")
        raise ApiError("Paper parha nahi ja saka, dobara koshish karein.", 502, code="ai_error")
    return _ok(201 if report["imported"] else 200, **report)


# ================================================================ Phase T9: papers
PAPER_LABELS = {"title": "Paper ka naam", "exam_name": "Exam ka naam", "subject": "Subject", "class_name": "Class",
                "exam_date": "Tareekh", "instructions": "Hidayat", "duration_minutes": "Waqt (minute)"}
MSG_ONLY_APPROVED = "Sirf manzoor sawal paper mein lag sakte hain."


def _paper_error(form):
    fields = {k: [str(m) for m in v] for k, v in form.errors.items()}
    for field, errs in form.errors.as_data().items():
        label = PAPER_LABELS.get(field)
        for e in errs:
            code = getattr(e, "code", None)
            params = getattr(e, "params", None) or {}
            if label and code == "required":
                msg = f"{label} likhein." if field != "subject" else "Subject chunein."
            elif label and code in ("invalid", "invalid_choice"):
                msg = f"{label} sahi likhein." if field != "exam_date" else "Tareekh sahi likhein (saal-mahina-din)."
            elif label and code == "max_length":
                msg = f"{label} bohat lamba hai."
            elif label and code == "min_value":
                msg = f"{label} {params.get('limit_value', 0)} ya is se zyada honi chahiye."
            else:
                msg = e.messages[0]
            return ApiError(msg, 400, fields=fields)
    return ApiError("Maloomat theek nahi.", 400, fields=fields)


def paper_json(p):
    """List aur detail dono ka basic hissa. p par n (sawal) aur tm (kul number) annotate ho to query bachti hai."""
    n = getattr(p, "n", None)
    total = getattr(p, "tm", None)
    if n is None:
        n = p.questions.count()
    if total is None:
        total = sum(q.marks for q in p.questions.all())
    total = total or 0
    target = p.target_marks
    return {
        "id": p.pk, "title": p.title, "exam_name": p.exam_name, "class_name": p.class_name,
        "exam_date": p.exam_date.isoformat() if p.exam_date else None,
        "instructions": p.instructions, "duration_minutes": p.duration_minutes,
        "subject": {"id": p.subject_id, "name": p.subject.name},
        "n_questions": n, "total_marks": total, "target_marks": target,
        "differs": target is not None and total != target,
        "source_job_id": p.source_job_id, "owner": p.owner.get_username(),
        "created": _iso(p.created),
    }


def paper_question_json(q):
    return {
        "id": q.pk, "qtype": q.qtype, "text": q.text,
        "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d} if q.qtype == Question.MCQ else {},
        "correct": q.correct, "answer_note": q.answer_note, "marks": q.marks, "difficulty": q.difficulty,
        "source_pages": q.source_pages, "approved": q.approved,
        "chapter": {"id": q.chapter_id, "title": q.chapter.title} if q.chapter_id else None,
    }


def _paper_qs(user):
    return (access.papers_for(user).select_related("subject", "owner", "source_job")
            .annotate(n=Count("questions", distinct=True), tm=Sum("questions__marks")))


def _my_paper(request, pk):
    """Paper (teacher: apna, admin: school ka); doosre ka 404."""
    return _obj(_paper_qs(request.user), pk, "Paper nahi mila.")


def _paper_reply(request, pk, _status=200, **extra):
    """Taaza paper + sections (ordered_questions ki tarteeb), har mutation ke baad yahi bhejte hain."""
    paper = _my_paper(request, pk)
    sections = paper.sections()
    out = []
    for s in sections:
        out.append({"code": s["code"], "label": s["label"], "marks": s["marks"],
                    "questions": [paper_question_json(q) for q in s["items"]]})
    total = sum(s["marks"] for s in sections)
    d = paper_json(paper)
    d["n_questions"] = sum(len(s["items"]) for s in sections)
    d["total_marks"] = total
    d["differs"] = paper.target_marks is not None and total != paper.target_marks
    d["sections"] = out
    return _ok(_status, paper=d, **extra)


def _int_list(value, label):
    if value in (None, ""):
        return []
    if not isinstance(value, (list, tuple)):
        raise ApiError(f"{label} ki list chahiye.", 400)
    out = []
    for v in value:
        if isinstance(v, bool) or not str(v).strip().isdigit():
            raise ApiError(f"{label} galat hai.", 400)
        if int(v) not in out:
            out.append(int(v))
    return out


@teacher_api("GET", "POST")
def papers(request):
    """GET: ?q=&subject=&page= . POST: naya paper {title, subject, ..., question_ids:[...] ya random_count}."""
    u = request.user
    if request.method == "POST":
        data = _data(request)
        ids = _int_list(data.get("question_ids"), "Sawalon")
        chosen = []
        if ids:
            found = {q.pk: q for q in access.questions_for(u).filter(approved=True, pk__in=ids)}
            if len(found) != len(set(ids)):
                raise ApiError("Kuch sawal nahi mile ya manzoor nahi hain. " + MSG_ONLY_APPROVED, 400)
            chosen = [found[i] for i in dict.fromkeys(ids)]      # bheje gaye ids ki tarteeb barqarar
        form_data = {k: ("" if data.get(k) is None else str(data.get(k)))
                     for k in ("title", "exam_name", "subject", "class_name", "exam_date", "instructions", "random_count")
                     if k in data}
        form_data.setdefault("duration_minutes", str(data.get("duration_minutes") or 30))
        form = PaperForm(form_data, user=u)
        if not form.is_valid():
            raise _paper_error(form)
        n = form.cleaned_data.get("random_count")
        with transaction.atomic():
            paper = form.save(commit=False)
            paper.owner = u
            paper.save()
            if not chosen and n:
                pool = list(access.questions_for(u).filter(subject=paper.subject, approved=True))
                chosen = random.sample(pool, min(n, len(pool)))
            paper.questions.set(chosen)
            paper.save_order([q.pk for q in chosen])
        return _paper_reply(request, paper.pk, 201)

    g = request.GET
    qs = _paper_qs(u)
    sid = _id_param(g.get("subject"), "Subject")
    if sid:
        qs = qs.filter(subject_id=sid)
    term = (g.get("q") or "").strip()[:100]
    if term:
        qs = qs.filter(title__icontains=term)
    page = Paginator(qs.order_by("-created", "-id"), web.LIST_PER_PAGE).get_page(g.get("page"))
    return _ok(papers=[paper_json(p) for p in page.object_list],
               page=page.number, pages=page.paginator.num_pages, total=page.paginator.count,
               subjects=[{"id": s.pk, "name": s.name} for s in access.subjects_for(u)])


@teacher_api("POST")
def job_paper(request, pk):
    """Review ke baad: job ke approved sawalon se paper (views.paper_from_job). Pending sawal shamil nahi."""
    job = _obj(_job_qs(request.user), pk, "Request nahi mili.")
    approved = list(job.questions.filter(approved=True).select_related("chapter"))
    if not approved:
        raise ApiError("Paper ke liye pehle kam az kam ek sawal manzoor karein.", 400, code="no_approved")
    data = _data(request)
    form_data = {k: str(data[k]) for k in ("title", "exam_name", "class_name", "exam_date", "instructions", "duration_minutes")
                 if data.get(k) is not None}
    form_data.setdefault("title", f"{job.book.title} - Test")
    form_data.setdefault("duration_minutes", "60")
    form = PaperBuildForm(form_data, user=request.user)
    if not form.is_valid():
        raise _paper_error(form)
    with transaction.atomic():
        paper = form.save(commit=False)
        paper.owner, paper.subject, paper.source_job = request.user, job.book.subject_for(request.user), job
        paper.save()
        paper.questions.set(approved)
        paper.save_order()
    pending = job.questions.filter(approved=False).count()
    return _paper_reply(request, paper.pk, 201, n_pending=pending)


@teacher_api("GET", "PUT", "DELETE")
def paper_detail(request, pk):
    paper = _my_paper(request, pk)
    if request.method == "GET":
        return _paper_reply(request, pk)
    if request.method == "DELETE":
        paper.delete()
        return _ok(deleted=True)
    data = _data(request)
    merged = {"title": paper.title, "exam_name": paper.exam_name, "subject": paper.subject_id,
              "class_name": paper.class_name, "exam_date": paper.exam_date.isoformat() if paper.exam_date else "",
              "instructions": paper.instructions, "duration_minutes": paper.duration_minutes}
    for k in merged:
        if k in data:
            merged[k] = "" if data[k] is None else data[k]
    merged = {k: str(v) for k, v in merged.items()}
    if settings.ONLINE_TESTS_ENABLED:                           # band ho to ye fields form mein hote hi nahi
        for f in ("is_online", "shuffle"):
            if getattr(paper, f):
                merged[f] = "on"
    form = PaperEditForm(merged, instance=paper, user=request.user)
    if not form.is_valid():
        raise _paper_error(form)
    form.save()
    return _paper_reply(request, pk)


def _paper_pool(request, paper, qtype=""):
    """Paper mein lagne wale sawal: school ke approved, isi subject ke, abhi paper mein nahi (views.paper_pick)."""
    cands = (access.questions_for(request.user).filter(subject=paper.subject, approved=True)
             .exclude(pk__in=paper.questions.values("pk")).select_related("chapter"))
    if qtype in ("MCQ", "SHORT", "LONG"):
        cands = cands.filter(qtype=qtype)
    return cands


@teacher_api("GET")
def paper_candidates(request, pk):
    """Add / swap ke liye sawal: ?swap=<qid> (usi qisam ke) ya ?type= , &chapter=ID|none &q= &page="""
    paper = _my_paper(request, pk)
    g = request.GET
    qtype = (g.get("type") or "").strip()
    swap = _id_param(g.get("swap"), "Sawal")
    if swap:
        qtype = _obj(paper.questions.all(), swap, "Yeh sawal is paper mein nahi hai.").qtype
    elif qtype and qtype not in ("MCQ", "SHORT", "LONG"):
        raise ApiError("Sawal ki qisam galat hai.", 400)
    cands = _paper_pool(request, paper, qtype)
    chap = (g.get("chapter") or "").strip()
    if chap == "none":
        cands = cands.filter(chapter__isnull=True)
    elif chap:
        if not chap.isdigit():
            raise ApiError("Chapter galat hai.", 400)
        cands = cands.filter(chapter_id=int(chap))
    term = (g.get("q") or "").strip()[:100]
    if term:
        cands = cands.filter(text__icontains=term)
    cands = cands.annotate(rank=web.TYPE_RANK).order_by(F("chapter__order").asc(nulls_last=True), "chapter_id", "rank", "id")
    page = Paginator(cands, web.LIST_PER_PAGE).get_page(g.get("page"))
    chapters = Chapter.objects.filter(questions__in=access.questions_for(request.user).filter(
        subject=paper.subject, approved=True)).distinct()
    return _ok(questions=[paper_question_json(q) for q in page.object_list],
               page=page.number, pages=page.paginator.num_pages, total=page.paginator.count,
               chapters=[{"id": c.pk, "title": c.title} for c in chapters])


@teacher_api("POST")
def paper_add(request, pk):
    """{question_id}: paper mein sawal shamil (sirf approved, isi subject ka, school ka)."""
    qid = _data(request).get("question_id")
    if qid is None or isinstance(qid, bool) or not str(qid).strip().isdigit():
        raise ApiError("Sawal chunein.", 400)
    with transaction.atomic():
        paper = _my_paper(request, pk)
        new = _obj(_paper_pool(request, paper), int(qid), "Yeh sawal nahi mila ya manzoor nahi hai.")
        ids = [x.id for x in paper.ordered_questions()]
        paper.questions.add(new)
        paper.save_order(ids + [new.id])
    return _paper_reply(request, pk)


def _paper_q(request, pk, qid):
    paper = _my_paper(request, pk)
    return paper, _obj(paper.questions.all(), qid, "Yeh sawal is paper mein nahi hai.")


@teacher_api("POST")
def paper_q_swap(request, pk, qid):
    """{new_id}: paper ke sawal ki jagah usi qisam ka dusra approved sawal, wohi position."""
    nid = _data(request).get("new_id")
    if nid is None or isinstance(nid, bool) or not str(nid).strip().isdigit():
        raise ApiError("Naya sawal chunein.", 400)
    with transaction.atomic():
        paper, old = _paper_q(request, pk, qid)
        new = _obj(_paper_pool(request, paper, old.qtype), int(nid), "Yeh sawal nahi mila ya badalne ke laiq nahi.")
        ids = [new.id if x.id == old.id else x.id for x in paper.ordered_questions()]
        paper.questions.add(new)
        paper.questions.remove(old)
        paper.save_order(ids)
    return _paper_reply(request, pk)


@teacher_api("POST")
def paper_q_remove(request, pk, qid):
    with transaction.atomic():
        paper, q = _paper_q(request, pk, qid)
        ids = [x.id for x in paper.ordered_questions() if x.id != q.id]
        paper.questions.remove(q)
        paper.save_order(ids)
    return _paper_reply(request, pk)


@teacher_api("POST")
def paper_q_move(request, pk, qid, direction):
    """up/down: usi section ke andar ek jagah; section ke kinare par kuch nahi badalta."""
    if direction not in ("up", "down"):
        raise Http404("Samt galat hai.")
    with transaction.atomic():
        paper, q = _paper_q(request, pk, qid)
        sections = paper.sections()
        flat = []
        for sec in sections:
            ids = [x.id for x in sec["items"]]
            if q.id in ids:
                i, j = ids.index(q.id), ids.index(q.id) + (-1 if direction == "up" else 1)
                if 0 <= j < len(ids):
                    ids[i], ids[j] = ids[j], ids[i]
            flat.extend(ids)
        paper.save_order(flat)
    return _paper_reply(request, pk)


# ================================================================ Phase T10: PDF, key, award list, print link
PRINT_SALT = "teacher-print-v1"
PRINT_SECONDS = 5 * 60
PRINT_KINDS = ("paper", "key", "award")
MSG_PRINT_EXPIRED = "Yeh print link ki muddat khatam ho gayi hai (5 minute). App mein wapas ja kar dobara kholein."


def _paper_has_arabic(paper):
    from .pdf import ARABIC
    return any(ARABIC.search(" ".join([q.text, q.option_a, q.option_b, q.option_c, q.option_d, q.answer_note]))
               for q in paper.ordered_questions())


@teacher_api("GET")
def paper_pdf(request, pk):
    """?key=1 : answer key. Urdu paper (font/shaping nahi) par PDF nahi banta: {needs_print_page: true}."""
    paper = _my_paper(request, pk)
    key = request.GET.get("key") == "1"
    try:
        from .pdf import build_paper_pdf, _urdu_font
    except ImportError:
        raise ApiError("Server par PDF ke liye reportlab install nahi hai. School admin/developer se rabta karein.", 503)
    if paper.questions.count() == 0:
        raise ApiError("Paper mein abhi koi sawal nahi. Pehle sawal shamil karein.", 400, code="empty_paper")
    if not _urdu_font() and _paper_has_arabic(paper):
        return _ok(needs_print_page=True, print_type="key" if key else "paper")
    sections, tot = web._paper_layout(paper)
    data = build_paper_pdf(paper, request.school, paper.owner.first_name, sections, tot, key=key)
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.title).strip("_") or f"paper_{paper.pk}"
    resp = HttpResponse(data, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{name}{"_key" if key else ""}.pdf"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


def _print_token(user, paper, kind, rows, lang=""):
    return signing.dumps({"p": paper.pk, "u": user.pk, "k": kind, "r": rows, "l": lang, "s": _pw_stamp(user)},
                         salt=PRINT_SALT, compress=False)


def _print_load(token):
    """(user, payload) agar link abhi chalta ho (5 minute, password wahi, account chalu), warna None."""
    try:
        payload = signing.loads(token, salt=PRINT_SALT, max_age=PRINT_SECONDS)
        uid, stamp = payload["u"], payload["s"]
        payload["p"], payload["k"], payload["r"]
    except (signing.BadSignature, KeyError, TypeError):
        return None
    user = get_user_model().objects.filter(pk=uid, is_active=True).first()
    if user is None or not constant_time_compare(stamp, _pw_stamp(user)):
        return None
    return user, payload


@teacher_api("GET")
def paper_print_link(request, pk):
    """?type=paper|key|award &rows=1..100 : 5 minute ka signed link (Bearer token URL mein kabhi nahi)."""
    paper = _my_paper(request, pk)
    kind = (request.GET.get("type") or "paper").strip()
    if kind not in PRINT_KINDS:
        raise ApiError("Print ki qisam galat hai (paper, key ya award).", 400)
    raw = (request.GET.get("rows") or "").strip()
    if raw and not raw.lstrip("-").isdigit():
        raise ApiError("Rows ki tadad sahi likhein.", 400)
    rows = min(max(int(raw) if raw else settings.AWARD_LIST_ROWS, 1), 100)
    raw_lang = (request.GET.get("lang") or "").strip()
    lang = paper_lang.normalize(raw_lang)
    if raw_lang and not lang:
        raise ApiError("Zaban galat hai (en, ur ya bi).", 400)
    token = _print_token(request.user, paper, kind, rows, lang)
    url = request.build_absolute_uri(reverse("api_teacher_print_page", args=[token]))
    return _ok(url=url, expires_in=PRINT_SECONDS, type=kind, rows=rows if kind == "award" else None,
               lang=web.paper_language(paper, lang))


def _html_msg(message, status):
    resp = HttpResponse(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                        f'<body style="font-family:sans-serif;padding:24px"><p>{message}</p></body>',
                        status=status, content_type="text/html; charset=utf-8")
    resp["Cache-Control"] = "no-store"
    return resp


class _PrintSchool:
    """School ka header (naam, address, phone, logo) print templates ke liye; logo signed link se."""

    def __init__(self, school, logo_url):
        self.institute_name = self.name = school.name
        self.address, self.phone = school.address, school.phone
        self.logo = SimpleNamespace(url=logo_url) if school.logo else None


@csrf_exempt
def print_page(request, token):
    """Signed link ka HTML page (web wale paper_print / award_list templates). Session/token nahi, sirf link."""
    if request.method != "GET":
        return _html_msg("Yeh tareeqa is address par nahi chalta.", 405)
    info = _print_load(token)
    if info is None:
        return _html_msg(MSG_PRINT_EXPIRED, 403)
    user, p = info
    paper = access.papers_for(user).select_related("owner").filter(pk=p["p"]).first()
    if paper is None:
        return _html_msg("Paper nahi mila.", 404)
    lang = "en" if p["k"] == "award" else web.paper_language(paper, p.get("l", ""))     # award list abhi English
    sections, tot = web._paper_layout(paper, lang)
    prof = _PrintSchool(access.school_of(user), reverse("api_teacher_print_logo", args=[token]))
    ctx = {"prof": prof, "teacher_name": paper.owner.first_name, "paper": paper, "sections": sections, "tot": tot,
           "L": paper_lang.labels(lang)}
    if p["k"] == "award":
        n = min(max(int(p["r"]), 1), 100)
        ctx.update(rows=range(1, n + 1), n=n)
        resp = render(request, "quiz/award_list.html", ctx)
    else:
        ctx["key"] = p["k"] == "key"
        resp = render(request, "quiz/paper_print.html", ctx)
    resp["Cache-Control"] = "private, no-store"
    resp["Referrer-Policy"] = "no-referrer"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@csrf_exempt
def print_logo(request, token):
    info = _print_load(token) if request.method == "GET" else None
    if info is None:
        return _html_msg(MSG_PRINT_EXPIRED, 403)
    school = access.school_of(info[0])
    ctype = mimetypes.guess_type(school.logo.name)[0] if school.logo else ""
    if ctype not in ("image/png", "image/jpeg", "image/webp"):
        return _html_msg("Logo nahi mila.", 404)
    try:
        fh = school.logo.open("rb")
    except (FileNotFoundError, ValueError):
        return _html_msg("Logo nahi mila.", 404)
    resp = FileResponse(fh, content_type=ctype)
    resp["Cache-Control"] = "private, no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ================================================================ Phase T11: push token
def _push_token_arg(request):
    token = teacher_push.clean_token(_data(request).get("token"))
    if not token:
        raise ApiError("Push token theek nahi.", 400)
    return token


@teacher_api("POST", "DELETE")
def push_token(request):
    """POST {token, device}: is phone ka FCM token save/refresh (login par aur token badalne par).
    DELETE {token}: is user ka woh token hata do. Doosre user ka token kabhi nahi hatta."""
    token = _push_token_arg(request)
    if request.method == "DELETE":
        return _ok(removed=teacher_push.remove_token(request.user, token))
    device = str(_data(request).get("device", "")).strip()[:100]
    created = teacher_push.register_token(request.user, token, device)
    return _ok(201 if created else 200, registered=True)


# ================================================================ Phase T13: school admin, account
MSG_PW_WEAK = "Naya password kamzor hai."
MSG_ACTIVE_JOBS = "Pehle chal rahe sawal-banane ke kaam khatam ya cancel karein, phir dobara koshish karein."


def _truthy(value):
    return value is True or str(value).strip().lower() in ("1", "true", "yes", "on")


def teacher_json(prof, me_id):
    u = prof.user
    return {
        "id": u.pk, "username": u.get_username(), "name": u.first_name or u.get_username(),
        "first_name": u.first_name, "role": prof.role, "is_admin": prof.role == Profile.ADMIN,
        "is_active": u.is_active, "is_me": u.pk == me_id,
        "must_change_password": prof.must_change_password,
    }


def _members(request):
    qs = Profile.objects.filter(school=request.school).select_related("user")
    # delete-account se saaf hue (anonymize) purane teacher list mein nahi dikhte
    qs = qs.exclude(user__username__startswith="deleted-", user__is_active=False)
    return qs.order_by("role", "user__username")


@teacher_api("GET", "POST", admin=True)
def teachers_api(request):
    """GET: school ke sab members. POST {username, password, first_name}: naya teacher (web wala TeacherForm)."""
    if request.method == "POST":
        form = TeacherForm(_data(request))
        if not form.is_valid():
            raise _form_error(form)
        limit_msg = billing.check_add_teacher(request.school)
        if limit_msg:
            raise ApiError(limit_msg, 403, code="plan_limit")
        with transaction.atomic():
            user = get_user_model().objects.create_user(
                form.cleaned_data["username"], password=form.cleaned_data["password"],
                first_name=form.cleaned_data["first_name"].strip())
            prof, _ = Profile.objects.update_or_create(
                user=user, defaults={"school": request.school, "role": Profile.TEACHER, "must_change_password": True})
        return _ok(201, teacher=teacher_json(prof, request.user.pk))
    return _ok(teachers=[teacher_json(p, request.user.pk) for p in _members(request)])


@teacher_api("POST", admin=True)
def teacher_toggle_api(request, pk):
    """Teacher ko deactivate (login band, push band) ya dobara activate. Admin khud ko nahi."""
    prof = _members(request).filter(user_id=pk, role=Profile.TEACHER).first()
    if prof is None:
        raise Http404("Teacher nahi mila.")
    u = prof.user
    u.is_active = not u.is_active
    u.save(update_fields=["is_active"])
    if not u.is_active:
        TeacherPushToken.objects.filter(user=u).delete()        # band account ko alert nahi
    return _ok(teacher=teacher_json(prof, request.user.pk))


@teacher_api("GET", "POST")
def school_api(request):
    """GET: school ki maloomat (sab). POST (sirf admin, multipart ya JSON): name, address, phone, logo (file),
    clear_logo. Jo field na bheji jaye woh jaisi hai waisi rehti hai. ProfileForm ke wahi rules (logo 2 MB, PNG/JPG/WebP)."""
    if request.method == "POST":
        _need_admin(request)
        data, cur = _data(request), request.school
        payload = {
            "first_name": request.user.first_name,          # ProfileForm naam na mitaye
            "name": str(data.get("name", cur.name)).strip(),
            "address": str(data.get("address", cur.address)).strip(),
            "phone": str(data.get("phone", cur.phone)).strip(),
        }
        if _truthy(data.get("clear_logo")):
            payload["logo-clear"] = "on"
        form = ProfileForm(payload, request.FILES or None, instance=cur, user=request.user, can_edit_school=True)
        if not form.is_valid():
            raise _form_error(form)
        form.save()
    return _ok(school=school_json(request.school), me=me_payload(request.user))


@teacher_api("POST")
def profile_api(request):
    """Apna naam badlo: {first_name}."""
    name = str(_data(request).get("first_name", "")).strip()
    if len(name) > 150:
        raise ApiError("Naam 150 harf se chhota hona chahiye.", 400)
    request.user.first_name = name
    request.user.save(update_fields=["first_name"])
    return _ok(me=me_payload(request.user))


def _check_password(request, password):
    """Maujooda password theek hai? Galat koshishon par login jaisa lockout (pw: key)."""
    key = _lock_key("pw:" + request.user.get_username(), _client_ip(request))
    if _fail_count(key) >= MAX_LOGIN_FAILS:
        raise ApiError(MSG_LOCKED, 429, code="locked")
    if not request.user.check_password(password):
        if _register_fail(key) >= MAX_LOGIN_FAILS:
            raise ApiError(MSG_LOCKED, 429, code="locked")
        raise ApiError("Maujooda password galat hai.", 400, code="bad_password")
    _clear_fails(key)


@teacher_api("POST")
def password_api(request):
    """{old_password, new_password, new_password2?}. Purane sab token band; is device ke liye naya token wapas aata hai."""
    _throttle(request, "password", request.user.pk)
    data = _data(request)
    old, new = str(data.get("old_password", "")), str(data.get("new_password", ""))
    if not old or not new:
        raise ApiError("Purana aur naya password dono likhein.", 400)
    if "new_password2" in data and str(data["new_password2"]) != new:
        raise ApiError("Naye password dono jagah ek jaise likhein.", 400)
    _check_password(request, old)
    if old == new:
        raise ApiError("Naya password purane se alag hona chahiye.", 400)
    try:
        validate_password(new, request.user)
    except ValidationError as e:
        raise ApiError(MSG_PW_WEAK + " " + " ".join(e.messages), 400, code="weak_password")
    user = request.user
    user.set_password(new)
    user.save(update_fields=["password"])
    Profile.objects.filter(user=user).update(must_change_password=False)
    user._tm_profile = None
    return _token_reply(user)


def _unique_deleted_name(user):
    base = f"deleted-{user.pk}"
    name, model = base, get_user_model()
    while model.objects.filter(username=name).exclude(pk=user.pk).exists():
        name += "_"
    return name


@teacher_api("POST")
def delete_account_api(request):
    """{password, confirm: true}. Sirf ek (akela) school admin ho to POORA school (users, kitabein, sawal, papers, logo)
    mita diya jata hai. Warna sirf is account ki zaati maloomat (username, naam, password, push) saaf hoti hain
    aur login hamesha ke liye band; school ke saajhe kitab/sawal/paper school ke paas rehte hain.
    Chal raha job ho to 409."""
    data = _data(request)
    if not _truthy(data.get("confirm")):
        raise ApiError(MSG_CONFIRM, 400, code="confirm")
    _check_password(request, str(data.get("password", "")))
    user, school = request.user, request.school
    only_admin = request.is_school_admin and not Profile.objects.filter(
        school=school, role=Profile.ADMIN, user__is_active=True).exclude(user=user).exists()

    scope = GenerationJob.objects.filter(owner__profile__school=school) if only_admin else \
        GenerationJob.objects.filter(owner=user)
    for job in scope.filter(status__in=[GenerationJob.QUEUED, GenerationJob.RUNNING]):
        services.refresh_job_state(job)                         # server restart se atki job pehle 'failed' ho jati hai
    if scope.filter(status__in=[GenerationJob.QUEUED, GenerationJob.RUNNING]).exists():
        raise ApiError(MSG_ACTIVE_JOBS, 409, code="active_jobs")

    if only_admin and Book.objects.filter(scope=Book.GLOBAL, owner__profile__school=school).exists():
        raise ApiError("Aap ke account se Global Library ki kitabein judi hain, account delete karne se woh sab "
                       "schools se mit jayengi. Pehle unhein Global Library se hatayein.", 409, code="global_books")

    files = []
    with transaction.atomic():
        if only_admin:
            ids = list(get_user_model().objects.filter(profile__school=school).values_list("pk", flat=True))
            files = [b.file.name for b in Book.objects.filter(owner_id__in=ids) if b.file]
            files += [pg.image.name for pg in BookPage.objects.filter(book__owner_id__in=ids) if pg.image]   # scan pages
            if school.logo:
                files.append(school.logo.name)
            for prof in Profile.objects.filter(user_id__in=ids).exclude(logo=""):
                files.append(prof.logo.name)
            get_user_model().objects.filter(pk__in=ids).delete()    # sab kuch cascade
            school.delete()
        else:
            TeacherPushToken.objects.filter(user=user).delete()
            user.username = _unique_deleted_name(user)
            user.first_name, user.email, user.is_active = "", "", False
            user.set_unusable_password()
            user.save()
    for name in files:                                          # file na mile to koi masla nahi
        try:
            default_storage.delete(name)
        except Exception:
            log.warning("delete-account: file hata nahi saka")
    return _ok(deleted="school" if only_admin else "account",
               message="Aap ka account delete ho gaya." if not only_admin else "School ka sara data delete ho gaya.")


# ---------------------------------------------------------------- Phase T14: app-info
def _int_setting(name, default):
    try:
        return max(0, int(getattr(settings, name, default)))
    except (TypeError, ValueError):
        return default


@public_api("GET")
def app_info(request):
    """App kholte hi: kam az kam build number (isse purani app 'update karein' screen par), aakhri build,
    update ka link aur madad ka text/contact. Bina token ke, taake login se pehle bhi check ho sake.
    Is mein koi secret nahi hota: sab settings (.env) ke chhote text hain."""
    min_build = _int_setting("TEACHER_APP_MIN_BUILD", 1)
    latest = max(_int_setting("TEACHER_APP_LATEST_BUILD", min_build), min_build)
    return _ok(
        app={
            "min_build": min_build,
            "latest_build": latest,
            "update_url": str(getattr(settings, "TEACHER_APP_UPDATE_URL", "") or "").strip(),
            "update_message": str(getattr(settings, "TEACHER_APP_UPDATE_MESSAGE", "") or "").strip()[:300],
        },
        support={
            "text": str(getattr(settings, "TEACHER_SUPPORT_TEXT", "") or "").strip()[:500],
            "phone": str(getattr(settings, "TEACHER_SUPPORT_PHONE", "") or "").strip()[:40],
            "email": str(getattr(settings, "TEACHER_SUPPORT_EMAIL", "") or "").strip()[:120],
        },
    )


def _plan_json(summary):
    exp = summary["expires"]
    return {**{k: summary[k] for k in ("plan", "limits", "usage")}, "expires": _iso(exp) if exp else None,
            "questions_left": None if summary["limits"]["questions_per_month"] <= 0
            else max(0, summary["limits"]["questions_per_month"] - summary["usage"]["questions_this_month"])}


@teacher_api("GET")
def plan_api(request):
    """GET api/teacher/plan/: school ka plan, hadein, is mahine ka istemal aur dastiyab plans."""
    summary = billing.usage_summary(request.school)
    plans = [{"code": p.code, "name": p.name, "description": p.description, "price": p.price,
              "period_days": p.period_days, "jobs_per_day": settings.MAX_JOBS_PER_DAY if p.jobs_per_day is None else p.jobs_per_day,
              "questions_per_month": p.questions_per_month, "max_teachers": p.max_teachers, "max_books": p.max_books}
             for p in billing.Plan.objects.filter(is_active=True)]
    return _ok(**_plan_json(summary), plans=plans, jobs_left=web._jobs_left(request.user))


def _notice_json(n):
    return {"id": n.pk, "kind": n.kind, "title": n.title, "body": n.body, "url": n.url,
            "created": _iso(n.created), "read": n.read_at is not None}


@teacher_api("GET", admin=True)
def notifications_api(request):
    """GET api/teacher/notifications/: school ki na-parhi notifications (plan khatam hone ki yaad dehani wagairah)."""
    items = list(Notification.objects.filter(school=request.school, read_at__isnull=True)[:20])
    return _ok(notifications=[_notice_json(n) for n in items], count=len(items))


@teacher_api("POST", admin=True)
def notification_read_api(request, pk):
    """POST api/teacher/notifications/<id>/read/: parha hua nishan lagao."""
    n = _obj(Notification.objects.filter(school=request.school), pk, "Notification nahi mili.")
    if n.read_at is None:
        Notification.objects.filter(pk=n.pk, read_at__isnull=True).update(read_at=timezone.now())
        n.refresh_from_db()
    return _ok(notification=_notice_json(n))


@teacher_api("GET", admin=True)
def referral_api(request):
    """GET api/teacher/referral/: school ka referral code, share link aur bulaye hue schools ka haal (sirf admin)."""
    info = referral.summary(request.school)
    link = request.build_absolute_uri(reverse("signup")) + "?ref=" + info["code"]
    return _ok(code=info["code"], link=link, reward_days=info["reward_days"], invited=info["invited"],
               paid=info["paid"], pending=info["pending"], days_earned=info["days_earned"],
               referrals=[{"school": r.referred.name, "status": r.status, "reward_days": r.reward_days,
                           "joined": _iso(r.created), "rewarded_at": _iso(r.rewarded_at)} for r in info["referrals"]])


def _usage_json(t):
    return {"calls": t["calls"], "input_tokens": t["input_tokens"], "output_tokens": t["output_tokens"],
            "total_tokens": t["total_tokens"], "cost_usd": float(t["cost_usd"]), "cost_pkr": float(t["cost_pkr"])}


@teacher_api("GET", admin=True)
def usage_api(request):
    """GET api/teacher/usage/ (sirf school admin): is mahine aur kul AI token/kharcha, user-wise aur mahine-wise."""
    school = request.school
    start = aiusage.month_start()
    return _ok(
        month=_usage_json(aiusage.summary(school, start)), total=_usage_json(aiusage.summary(school)),
        users=[{"username": r["username"], "calls": r["calls"], "tokens": r["tokens"],
                "cost_usd": float(r["cost_usd"]), "cost_pkr": float(r["cost_pkr"])} for r in aiusage.by_user(school, start)],
        months=[{"label": m["label"], **_usage_json(m)} for m in aiusage.by_month(school, 6)],
        usd_to_pkr=settings.USD_TO_PKR)
