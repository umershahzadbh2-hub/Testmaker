"""Referral (Step 20): doosre school ko bulao, wo pehli payment kare to aap ko 1 mahina free.

- Har school ka apna code (pehli baar zaroorat par khud banta hai).
- Naya school signup par code likhe (ya ?ref=CODE wala link kholay) -> Referral row (pending) banti hai.
- Naya school pehli asal payment kare (Subscription: rakam > 0, source admin/payment) -> signal yahan
  reward_on_payment() bulata hai -> bulane wale ko REFERRAL_REWARD_DAYS din milte hain.
- Bachao: school khud ko refer nahi kar sakta; ek naya school sirf ek referral; reward ek hi baar;
  trial/referral wali subscriptions "payment" nahi ginti jatin; har school ke reward ki had (REFERRAL_MAX_REWARDS).
"""
import logging
import random
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import billing, reminders
from .models import Plan, Referral, School, Subscription

log = logging.getLogger(__name__)

# 0/O aur 1/I/L jaise milte julte huruf nahi, taake SMS/WhatsApp par code galat na parha jaye
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 8
MSG_BAD_CODE = "Yeh referral code theek nahi. Dobara check karein, ya khali chhor dein."
PAID_SOURCES = (Subscription.SRC_ADMIN, Subscription.SRC_PAYMENT)


def normalize(code):
    """Spaces/dash hata kar BARE HURUF: 'abcd-2345' -> 'ABCD2345'."""
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())[:12]


def _new_code():
    for _ in range(20):
        code = "".join(random.choices(ALPHABET, k=CODE_LEN))
        if not School.objects.filter(referral_code=code).exists():
            return code
    raise RuntimeError("referral code nahi ban saka")


def code_for(school):
    """School ka referral code; na ho to banakar save kar deta hai."""
    if school.referral_code:
        return school.referral_code
    for _ in range(5):
        try:
            with transaction.atomic():
                school.referral_code = _new_code()
                school.save(update_fields=["referral_code"])
            return school.referral_code
        except IntegrityError:              # do requests ek saath ek hi code par aa gaye: dobara
            school.referral_code = None
    raise RuntimeError("referral code save nahi hua")


def school_by_code(code):
    code = normalize(code)
    return School.objects.filter(referral_code=code).first() if code else None


def reward_days():
    return int(getattr(settings, "REFERRAL_REWARD_DAYS", 30))


def max_rewards():
    return int(getattr(settings, "REFERRAL_MAX_REWARDS", 12))


def attach(referred, code, ip=None):
    """Naye school ko code se jodo. Code khali ho to None. Galat code ya khud ko refer karna: ValueError(message)."""
    if not normalize(code):
        return None
    referrer = school_by_code(code)
    if referrer is None:
        raise ValueError(MSG_BAD_CODE)
    if referrer.pk == referred.pk:
        raise ValueError("School apna hi referral code istemal nahi kar sakta.")
    if Referral.objects.filter(referred=referred).exists():
        raise ValueError("Is school ka referral pehle se darj hai.")
    try:
        with transaction.atomic():
            return Referral.objects.create(referrer=referrer, referred=referred, code=referrer.referral_code,
                                           signup_ip=ip or None)
    except IntegrityError:
        raise ValueError("Is school ka referral pehle se darj hai.")


def is_real_payment(sub):
    return sub.amount_pkr > 0 and sub.source in PAID_SOURCES and sub.status == Subscription.ACTIVE


def _reward_plan(sub):
    """Free referrer ko kaun sa plan den: wohi jo naye school ne kharida; na ho to sab se sasta paid plan."""
    if sub.plan_id and not sub.plan.is_free:
        return sub.plan
    return Plan.objects.filter(is_active=True, price__gt=0).order_by("price", "id").first()


def _grant(referrer, sub, days):
    """Bulane wale school ko `days` din do. (status, note) lautata hai."""
    cur = billing.current_subscription(referrer)
    if cur and not cur.plan.is_free and cur.expires:
        cur.expires = cur.expires + timedelta(days=days)
        cur.save(update_fields=["expires"])
        reminders.clear_notices(referrer)              # muddat barh gayi: expiry ka banner hata do
        return Referral.REWARDED, f"{cur.plan.name} plan {days} din barha diya"
    if cur and not cur.plan.is_free and cur.expires is None:
        return Referral.SKIPPED, "plan pehle se bila muddat hai, barhane ki zaroorat nahi"
    plan = _reward_plan(sub)
    if plan is None:
        return Referral.SKIPPED, "koi paid plan maujood nahi, reward nahi diya ja saka"
    billing.assign_plan(referrer, plan, days=days, source=Subscription.SRC_REFERRAL, amount=0,
                        note=f"Referral reward ({sub.school.name})"[:200])
    return Referral.REWARDED, f"{plan.name} plan {days} din free diya"


def reward_on_payment(sub):
    """Subscription ban'ne par (signal): naye school ki pehli asal payment ho to bulane wale ko reward.
    Referral None ho ya pehle reward mil chuka ho to kuch nahi hota. Kabhi exception bahar nahi phenkta."""
    if not is_real_payment(sub):
        return None
    try:
        with transaction.atomic():
            ref = (Referral.objects.select_for_update().select_related("referrer", "referred")
                   .filter(referred_id=sub.school_id, status=Referral.PENDING).first())
            if ref is None:
                return None
            days = reward_days()
            cap = max_rewards()
            if days <= 0:
                status, note = Referral.SKIPPED, "referral reward band hai"
            elif cap and Referral.objects.filter(referrer=ref.referrer, status=Referral.REWARDED).count() >= cap:
                status, note = Referral.SKIPPED, f"is school ke {cap} rewards poore ho chuke"
            else:
                status, note = _grant(ref.referrer, sub, days)
            ref.status = status
            ref.note = note[:200]
            ref.reward_days = days if status == Referral.REWARDED else 0
            ref.rewarded_at = timezone.now()
            ref.save(update_fields=["status", "note", "reward_days", "rewarded_at"])
            return ref
    except Exception:
        log.exception("referral reward fail hua (school %s)", sub.school_id)
        return None


def summary(school):
    """Referral page aur API ke liye ek dict."""
    refs = list(Referral.objects.filter(referrer=school).select_related("referred"))
    rewarded = [r for r in refs if r.status == Referral.REWARDED]
    return {
        "code": code_for(school),
        "reward_days": reward_days(),
        "invited": len(refs),
        "paid": len(rewarded),
        "pending": sum(1 for r in refs if r.status == Referral.PENDING),
        "days_earned": sum(r.reward_days for r in rewarded),
        "referrals": refs,
        "received_from": Referral.objects.filter(referred=school).select_related("referrer").first(),
    }
