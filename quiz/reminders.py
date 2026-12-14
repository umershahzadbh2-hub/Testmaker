"""Plan expiry ki yaad dehani (Step 21): plan khatam hone se REMINDER_DAYS (default 7) din pehle.

Roz ek dafa chalta hai (python manage.py send_expiry_reminders). Har school ke chalte paid/trial plan ke liye:
- app ke andar notification (school admin ko banner, "Renew" link ke sath),
- school ke har admin ko email (jis ka email darj ho) aur teacher app par push (jis ke phone ka token ho).

Dobara na jaye: Subscription.reminder_sent_for mein wo `expires` likha jata hai jis ki yaad dehani ja chuki. Command
din mein kitni bhi baar chale, ek muddat ke liye ek hi yaad dehani jati hai. Muddat barh jaye (renew, referral reward)
to expires badal jata hai aur naye expiry ke qareeb phir yaad dehani jati hai.
WhatsApp abhi nahi: uska gateway Feature 13 mein lagega.
"""
import logging
import math
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone, formats

from . import billing, teacher_push
from .models import Notification, Profile, Subscription

log = logging.getLogger(__name__)


def reminder_days():
    return int(getattr(settings, "REMINDER_DAYS", 7))


def renew_path():
    return reverse("plan")


def renew_url():
    """Email/push ke liye pura link (SITE_URL .env mein ho to), warna sirf rasta."""
    base = getattr(settings, "SITE_URL", "") or ""
    return f"{base}{renew_path()}" if base else renew_path()


def due_subscriptions(now=None, days=None):
    """Wo chalti subscriptions jin ki muddat `days` din ke andar khatam hogi aur jin ki yaad dehani abhi nahi gayi.
    Free plan par muddat nahi hoti, is liye wo shamil nahi."""
    now = now or timezone.now()
    days = reminder_days() if days is None else days
    if days <= 0:
        return []
    subs = (Subscription.objects.filter(status=Subscription.ACTIVE, starts__lte=now, expires__gt=now,
                                        expires__lte=now + timedelta(days=days), plan__price__gt=0)
            .select_related("plan", "school").order_by("expires", "id"))
    out = []
    for sub in subs:
        if sub.reminder_sent_for == sub.expires:
            continue                                   # is muddat ki yaad dehani ja chuki
        cur = billing.current_subscription(sub.school)
        if cur is None or cur.pk != sub.pk:
            continue                                   # school ka asal chalta plan koi aur hai
        out.append(sub)
    return out


def days_left(sub, now=None):
    now = now or timezone.now()
    return max(1, math.ceil((sub.expires - now).total_seconds() / 86400))


def message_for(sub, now=None):
    """(title, body) Roman Urdu mein."""
    n = days_left(sub, now)
    when = formats.date_format(timezone.localtime(sub.expires), "d M Y")
    left = "1 din" if n == 1 else f"{n} din"
    title = f"{sub.plan.name} plan {left} mein khatam"
    body = (f"{sub.school.name}: aap ka {sub.plan.name} plan {when} ko khatam ho raha hai ({left} baqi). "
            f"Plan chalta rakhne ke liye abhi renew karein.")
    return title, body


def school_admins(school):
    """School ke active admin users."""
    return [p.user for p in Profile.objects.filter(school=school, role=Profile.ADMIN, user__is_active=True)
            .select_related("user")]


def _claim(sub):
    """Is muddat ki yaad dehani apne naam likh lo. True sirf us ek caller ko jo pehle pahunche
    (do command ek saath chalen to bhi duplicate nahi)."""
    n = (Subscription.objects.filter(pk=sub.pk, expires=sub.expires, status=Subscription.ACTIVE)
         .filter(Q(reminder_sent_for__isnull=True) | ~Q(reminder_sent_for=sub.expires))
         .update(reminder_sent_for=sub.expires))
    return n == 1


def clear_notices(school):
    """School ne renew kar liya (ya muddat barh gayi): purani yaad dehani ke banner hata do."""
    return Notification.objects.filter(school=school, kind=Notification.PLAN_EXPIRY, read_at__isnull=True) \
        .update(read_at=timezone.now())


def send_one(sub, now=None):
    """Ek subscription ki yaad dehani bhejo. {'email': n, 'push': n} ya None (kisi aur ne pehle bhej di)."""
    now = now or timezone.now()
    title, body = message_for(sub, now)
    with transaction.atomic():
        if not _claim(sub):
            return None
        clear_notices(sub.school)                      # purana banner naye se badal jaye
        Notification.objects.create(school=sub.school, kind=Notification.PLAN_EXPIRY, title=title[:120],
                                    body=body[:300], url=renew_path())
    sent = {"email": 0, "push": 0}
    link = renew_url()
    users = school_admins(sub.school)
    emails = sorted({u.email.strip() for u in users if (u.email or "").strip()})
    if emails:
        mail_body = f"{body}\n\nRenew karne ke liye: {link if link.startswith('http') else 'app/website mein Plan page kholein'}\n"
        try:
            send_mail(f"Plan reminder: {title}", mail_body, settings.DEFAULT_FROM_EMAIL, emails, fail_silently=False)
            sent["email"] = len(emails)
        except Exception as e:                         # email ka masla baqi channels ko na rokay
            log.warning("expiry email nahi gayi (school %s): %s", sub.school_id, type(e).__name__)
    for u in users:
        res = teacher_push.notify_teacher(u, title, body, {"type": "plan_expiry", "url": link}, wait=True)
        sent["push"] += int(res.get("sent", 0) or 0)
    return sent


def run(now=None, days=None, dry_run=False):
    """Sab due schools ko yaad dehani. {'due': n, 'sent': n, 'email': n, 'push': n, 'schools': [...]}"""
    now = now or timezone.now()
    due = due_subscriptions(now, days)
    out = {"due": len(due), "sent": 0, "email": 0, "push": 0, "schools": []}
    for sub in due:
        out["schools"].append(f"{sub.school.name} ({sub.plan.name}, {days_left(sub, now)} din)")
        if dry_run:
            continue
        try:
            res = send_one(sub, now)
        except Exception:
            log.exception("expiry reminder fail hua (subscription %s)", sub.pk)
            continue
        if res is not None:
            out["sent"] += 1
            out["email"] += res["email"]
            out["push"] += res["push"]
    return out
