"""Teacher app ko push notification (Phase T11): Firebase Cloud Messaging HTTP v1.

- Secret sirf server ke .env mein: FCM_SERVICE_ACCOUNT_JSON (JSON file ka path ya poora JSON aik line mein).
- Package: google-auth + requests (requirements.txt). Na hon ya secret na ho to push chup-chap band,
  server kabhi crash nahi karta, sirf log mein ek line likhi jati hai.
- notify_teacher() kabhi exception nahi uthata: push ka masla job ko kabhi nahi rokta.
- Token, secret ya private key kisi log/jawab mein nahi aati (token ke sirf aakhri 6 harf).
"""
import json
import logging
import re
import threading

from django.conf import settings
from django.db import connections

from .models import TeacherPushToken

log = logging.getLogger(__name__)

CHANNEL_ID = "kaam_updates"                 # app mein 'Kaam ke updates' (high importance), T12
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
SEND_TIMEOUT = 10                           # seconds
MAX_TOKENS_PER_USER = 10                    # purane phones ke token jama na hon
TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-:.]{20,512}$")

_lock = threading.Lock()
_cache = {"raw": None, "info": None, "creds": None}


# ---------------------------------------------------------------- config
def _load_info():
    """Service-account dict (ya None). Setting JSON ho ya file ka path, dono chalte hain."""
    raw = (getattr(settings, "FCM_SERVICE_ACCOUNT_JSON", "") or "").strip()
    if not raw:
        return None
    if _cache["raw"] == raw and _cache["info"] is not None:
        return _cache["info"]
    try:
        if raw.startswith("{"):
            info = json.loads(raw)
        else:
            with open(raw, encoding="utf-8") as fh:
                info = json.load(fh)
    except (OSError, ValueError):
        log.warning("FCM_SERVICE_ACCOUNT_JSON parh nahi saka (path ya JSON theek nahi); push band.")
        return None
    if not isinstance(info, dict) or not info.get("project_id") or not info.get("private_key") \
            or not info.get("client_email"):
        log.warning("FCM_SERVICE_ACCOUNT_JSON mein project_id/private_key/client_email nahi; push band.")
        return None
    with _lock:
        _cache.update(raw=raw, info=info, creds=None)
    return info


def is_configured():
    return _load_info() is not None


def project_id():
    info = _load_info()
    return info["project_id"] if info else ""


def _access_token():
    """OAuth2 access token (google-auth), mehfooz rakha jata hai aur khud refresh hota hai."""
    info = _load_info()
    if info is None:
        raise RuntimeError("FCM ka secret set nahi.")
    from google.oauth2 import service_account            # optional package: zaroorat par hi import
    from google.auth.transport.requests import Request
    with _lock:
        creds = _cache["creds"]
        if creds is None:
            creds = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
            _cache["creds"] = creds
        if not creds.valid:
            creds.refresh(Request())
        return creds.token


# ---------------------------------------------------------------- tokens
def clean_token(value):
    """Theek FCM token string ya None."""
    value = str(value or "").strip()
    return value if TOKEN_RE.match(value) else None


def register_token(user, token, device=""):
    """Token save/refresh. True agar naya bana. Wahi phone doosre user ka ho to is user ko mil jata hai."""
    obj, created = TeacherPushToken.objects.update_or_create(
        token=token, defaults={"user": user, "device": (device or "")[:100]})
    keep = list(TeacherPushToken.objects.filter(user=user).values_list("pk", flat=True)[:MAX_TOKENS_PER_USER])
    TeacherPushToken.objects.filter(user=user).exclude(pk__in=keep).delete()
    return created


def remove_token(user, token):
    """Is user ka yeh token hata do (logout par). Hata hua count wapas."""
    token = clean_token(token)
    if not token:
        return 0
    return TeacherPushToken.objects.filter(user=user, token=token).delete()[0]


# ---------------------------------------------------------------- sending
def _short(token):
    return "..." + token[-6:]


def _payload(token, title, body, data):
    msg = {
        "token": token,
        "notification": {"title": str(title)[:100], "body": str(body)[:300]},
        "data": {str(k): str(v) for k, v in (data or {}).items()},      # FCM data sirf string
        "android": {"priority": "HIGH", "notification": {"channel_id": CHANNEL_ID}},
    }
    return {"message": msg}


def _send_one(session, url, bearer, token, title, body, data):
    """('ok'|'dead'|'fail', detail). 'dead' = token ab kisi kaam ka nahi, hata dena chahiye."""
    import requests
    try:
        r = session.post(url, json=_payload(token, title, body, data), timeout=SEND_TIMEOUT,
                         headers={"Authorization": f"Bearer {bearer}"})
    except requests.RequestException as e:
        return "fail", f"internet: {type(e).__name__}"
    if r.status_code == 200:
        return "ok", ""
    status = ""
    try:
        status = (r.json().get("error") or {}).get("status", "")
    except ValueError:
        pass
    if r.status_code == 404 or status in ("UNREGISTERED", "NOT_FOUND"):
        return "dead", status or "404"
    if r.status_code == 400 and status == "INVALID_ARGUMENT":
        return "dead", status                     # kharab/purana token
    return "fail", f"{r.status_code} {status}".strip()


def _send_all(tokens, title, body, data):
    """Sab tokens par bhejo. {'sent': n, 'removed': n, 'failed': n, 'errors': [...]}. Exception nahi uthata."""
    out = {"sent": 0, "removed": 0, "failed": 0, "errors": []}
    try:
        import requests
        bearer = _access_token()
        url = f"https://fcm.googleapis.com/v1/projects/{project_id()}/messages:send"
        dead = []
        with requests.Session() as session:
            for t in tokens:
                state, detail = _send_one(session, url, bearer, t, title, body, data)
                if state == "ok":
                    out["sent"] += 1
                elif state == "dead":
                    dead.append(t)
                else:
                    out["failed"] += 1
                    out["errors"].append(f"{_short(t)}: {detail}")
        if dead:
            out["removed"] = TeacherPushToken.objects.filter(token__in=dead).delete()[0]
    except ImportError:
        out["failed"] = len(tokens)
        out["errors"].append("google-auth/requests install nahi (pip install -r requirements.txt)")
        log.warning("Push nahi gayi: google-auth ya requests install nahi.")
    except Exception as e:                        # secret/network/Google ka koi bhi masla
        out["failed"] = len(tokens) - out["sent"] - out["removed"]
        out["errors"].append(type(e).__name__)
        log.warning("Push nahi gayi: %s", type(e).__name__)
    return out


def notify_teacher(user, title, body, data=None, wait=True):
    """User ke sab phones par push. Kabhi exception nahi uthata.

    wait=True: bhej kar nateeja dict wapas. wait=False: alag thread mein bhejo (job ki thread nahi rukti),
    foran {'queued': n} wapas. Secret ya token na ho to {'sent': 0, 'skipped': 'reason'}."""
    try:
        if not is_configured():
            return {"sent": 0, "removed": 0, "failed": 0, "errors": [], "skipped": "not_configured"}
        if not getattr(user, "is_active", True):
            return {"sent": 0, "removed": 0, "failed": 0, "errors": [], "skipped": "inactive"}
        tokens = list(TeacherPushToken.objects.filter(user=user).values_list("token", flat=True))
        if not tokens:
            return {"sent": 0, "removed": 0, "failed": 0, "errors": [], "skipped": "no_tokens"}
        if wait:
            return _send_all(tokens, title, body, data)

        def work():
            try:
                _send_all(tokens, title, body, data)
            finally:
                for conn in connections.all():       # thread ke apne DB connections band
                    if not conn.in_atomic_block:     # transaction ke andar band karna MySQL par transaction kharab karta hai
                        conn.close()
        threading.Thread(target=work, daemon=True).start()
        return {"queued": len(tokens)}
    except Exception as e:
        log.warning("notify_teacher masla: %s", type(e).__name__)
        return {"sent": 0, "removed": 0, "failed": 1, "errors": [type(e).__name__]}


# ---------------------------------------------------------------- job events
def _trim(text, n=140):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def job_message(job, event, made=0):
    """(title, body, data) job ke event ke liye. event: done | failed | cancelled."""
    book = getattr(getattr(job, "book", None), "title", "") or "Kitab"
    data = {"type": f"job_{event}", "job_id": job.pk, "book_id": job.book_id, "screen": "review"}
    if event == "done":
        n = f"{made} sawal" if made else "Sawal"
        return "Sawal tayyar hain", f"{book}: {n} ban gaye. Review karein.", data
    if event == "failed":
        extra = f" {made} sawal ban chuke hain." if made else ""
        return "Kaam ruk gaya", _trim(f"{book}: dobara koshish karein.{extra}"), data
    return "Kaam cancel ho gaya", _trim(f"{book}: {made} sawal review mein maujood hain." if made
                                        else f"{book}: kaam cancel ho gaya."), data


def notify_job_event(job_id, event):
    """services.py yahan se bulata hai (job khatam hone par). Kabhi exception nahi uthata, kabhi nahi rukta."""
    try:
        if not is_configured():
            return
        from .models import GenerationJob, Question
        job = GenerationJob.objects.select_related("book", "owner").filter(pk=job_id).first()
        if job is None:
            return
        made = Question.objects.filter(generation_id=job_id).count()
        title, body, data = job_message(job, event, made)
        notify_teacher(job.owner, title, body, data,
                       wait=not getattr(settings, "TEACHER_PUSH_ASYNC", True))
    except Exception as e:
        log.warning("job push masla: %s", type(e).__name__)
