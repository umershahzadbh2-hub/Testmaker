"""School / role access: kaun si cheez kaun dekh sakta hai.

- Har user ek School ka member hai (Profile.school). Pehli dafa zaroorat par khud ban jata hai.
- Subjects aur question bank school mein shared hain.
- Books teen qism ki (Book.scope):
    global   : sab schools ko nazar aaye (draft sirf platform admin ko); sirf platform admin badle
    school   : usi school ko nazar aaye; school admin badle
    personal : uploader teacher aur us ke school admin ko nazar aaye; wahi dono badlein
  Adhoori (draft) school/personal book sirf uske owner ko nazar aati hai.
  Dekhne ka rule books_for / chapters_for, badalne ka rule can_manage_book.
- Teacher sirf apne papers aur jobs dekhta hai; school admin sab dekhta hai.
- Global books ke siwa doosre school ka koi data kabhi nazar nahi aata (queryset hi mehdood hai).
"""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.db.models import Q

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
    """Jo books user DEKH sakta hai (inse sawal aur paper bana sakta hai). Badalne ke liye can_manage_book."""
    school = school_of(user)
    shared = Q(scope=Book.GLOBAL)
    if not user.is_staff:                       # adhoori global book sirf platform admin ko
        shared &= Q(status=Book.READY)
    finished = Q(status=Book.READY) | Q(owner=user)       # school/personal ki adhoori (draft) scan book sirf uske owner ko
    own_school = Q(scope=Book.SCHOOL, owner__profile__school=school) & finished
    personal = Q(scope=Book.PERSONAL, owner__profile__school=school) & finished
    if not is_school_admin(user):
        personal &= Q(owner=user)
    return Book.objects.filter(shared | own_school | personal)


def chapters_for(user):
    return Chapter.objects.filter(book__in=books_for(user))


# ---- books badalna (edit, delete, chapters) ----
BOOK_DENIED = {
    Book.GLOBAL: "Global book sirf platform admin badal sakta hai.",
    Book.SCHOOL: "School book sirf school admin badal sakta hai.",
    Book.PERSONAL: "Yeh book sirf us ka teacher ya school admin badal sakta hai.",
}


def can_manage_book(user, book):
    if book.scope == Book.GLOBAL:
        return user.is_staff
    if school_of(book.owner).pk != school_of(user).pk:
        return False
    if is_school_admin(user):
        return True
    return book.scope == Book.PERSONAL and book.owner_id == user.pk


def require_manage_book(user, book):
    if not can_manage_book(user, book):
        raise PermissionDenied(BOOK_DENIED[book.scope])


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
