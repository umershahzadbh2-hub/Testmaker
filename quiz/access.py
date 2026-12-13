"""School / role access: kaun si cheez kaun dekh sakta hai.

- Har user ek School ka member hai (Profile.school). Pehli dafa zaroorat par khud ban jata hai.
- Book library, subjects aur question bank school mein shared hain.
- Teacher sirf apne papers aur jobs dekhta hai; school admin sab dekhta hai.
- Doosre school ka koi data kabhi nazar nahi aata (queryset hi us school tak mehdood hai).
"""
from functools import wraps

from django.core.exceptions import PermissionDenied

from .models import Book, Chapter, GenerationJob, Paper, Profile, Question, School, Subject


def ensure_profile(user):
    """Profile aur School dono ka maujood hona yaqeeni banao (purane users ke liye bhi)."""
    cached = getattr(user, "_tm_profile", None)
    if cached is not None:
        return cached
    prof, _ = Profile.objects.select_related("school").get_or_create(user=user)
    if prof.school_id is None:
        prof.school = School.objects.create(
            name=prof.institute_name or f"{user.get_username()} school",
            address=prof.address, phone=prof.phone, logo=prof.logo.name if prof.logo else "")
        prof.role = Profile.ADMIN      # apna school banane wala uska admin hota hai
        prof.save(update_fields=["school", "role"])
    user._tm_profile = prof        # ek request mein baar baar query na ho
    return prof


def school_of(user):
    return ensure_profile(user).school


def is_school_admin(user):
    return ensure_profile(user).role == Profile.ADMIN


def admin_required(view):
    """Sirf school admin; teacher ko 403."""
    @wraps(view)
    def wrapper(request, *a, **kw):
        if not is_school_admin(request.user):
            raise PermissionDenied("Yeh kaam sirf school admin kar sakta hai.")
        return view(request, *a, **kw)
    return wrapper


# ---- shared (poore school ke liye) ----
def subjects_for(user):
    return Subject.objects.filter(owner__profile__school=school_of(user))


def books_for(user):
    return Book.objects.filter(owner__profile__school=school_of(user))


def chapters_for(user):
    return Chapter.objects.filter(book__owner__profile__school=school_of(user))


def questions_for(user):
    """Question bank: school ke sab sawal (dekhne aur paper mein lagane ke liye)."""
    return Question.objects.filter(owner__profile__school=school_of(user))


# ---- personal (teacher: apna, admin: poore school ka) ----
def editable_questions(user):
    qs = questions_for(user)
    return qs if is_school_admin(user) else qs.filter(owner=user)


def papers_for(user):
    qs = Paper.objects.filter(owner__profile__school=school_of(user))
    return qs if is_school_admin(user) else qs.filter(owner=user)


def jobs_for(user):
    qs = GenerationJob.objects.filter(owner__profile__school=school_of(user))
    return qs if is_school_admin(user) else qs.filter(owner=user)


def create_missing_schools(**kwargs):
    """migrate ke baad: har purane user ke liye ek School bana do (kuch khota nahi)."""
    from django.contrib.auth import get_user_model
    try:
        from django.db import transaction
        for u in get_user_model().objects.filter(profile__school__isnull=True) | \
                get_user_model().objects.filter(profile__isnull=True):
            with transaction.atomic():
                ensure_profile(u)
    except Exception:       # tables abhi tayyar nahi (adhoori migration) to chup chap guzar jao
        pass
