"""Book Library Step 5: scan pages ka server (web aur teacher app dono isi ko chalate hain).

Kaam: draft scan book banana, ek page upload (image -> WebP), page badalna, delete, tarteeb badalna,
book finish karna. Har image Pillow se jaanchi jati hai (asli image, EXIF rotation, lambi side <= 2000 px,
WebP quality 75). Access ka koi naya logic nahi: access.books_for / can_manage_book hi use hote hain.

Galti par ScanError(message, status, code) uthti hai; web aur API ke views use JSON mein badal dete hain.
Page numbers hamesha 1..N, bina khali jagah ke (delete ke baad bhi).
"""
import hashlib
import logging

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, Max

from . import access, billing
from .models import Book, BookPage, Subject
from .scanimg import ScanError, max_pages, max_side, to_webp      # noqa: F401 (dosri files yahin se lete hain)

log = logging.getLogger(__name__)

RENUMBER_OFFSET = 1_000_000        # tarteeb badalte waqt unique (book, number) na tootay


# ---------------------------------------------------------------- permissions
def book_for_pages(user, pk):
    """Wohi book jo user dekh sakta hai (warna 404) aur jise badal sakta hai (warna 403). Sirf scan books."""
    book = access.books_for(user).filter(pk=pk).first()
    if book is None:
        raise ScanError("Book nahi mili.", 404, "not_found")
    try:
        access.require_manage_book(user, book)
    except PermissionDenied as e:
        raise ScanError(str(e), 403, "forbidden")
    if book.source != Book.SCAN:
        raise ScanError("Yeh PDF wali book hai, is ke pages nahi badle ja sakte.", 400, "not_scan")
    return book


def viewable_book(user, pk):
    """Page dekhne ke liye: sirf books_for (404 warna). Badalne ki ijazat zaroori nahi."""
    book = access.books_for(user).filter(pk=pk).first()
    if book is None:
        raise ScanError("Book nahi mili.", 404, "not_found")
    return book


def structure_locked(book):
    """Pages ki tadad/tarteeb tab tak badal sakti hai jab tak chapters aur sawal in numbers par na tike hon."""
    if book.status == Book.DRAFT:
        return False
    return book.chapters.exists() or book.questions.exists()


def _need_open(book):
    if structure_locked(book):
        raise ScanError("Is book ke chapters ya sawal in page numbers par bane hain, is liye pages ki tadad ya "
                        "tarteeb nahi badal sakti. Page badalna (dobara photo) mumkin hai.", 409, "locked")


# ---------------------------------------------------------------- create draft
def default_scope(user):
    return Book.SCHOOL if access.is_school_admin(user) else Book.PERSONAL


def create_draft(user, title, scope=None, class_name="", board="", subject_id=None, subject_name=""):
    """Adhoori scan book (status draft, source scan). Wohi ijazat jo PDF upload mein hai."""
    title = (title or "").strip()
    if not title:
        raise ScanError("Kitab ka naam likhein.", 400, "title_required")
    scope = scope or default_scope(user)
    if scope not in (Book.GLOBAL, Book.SCHOOL, Book.PERSONAL):
        raise ScanError("Book ki qism galat hai.", 400, "bad_scope")
    if scope == Book.GLOBAL and not user.is_staff:
        raise ScanError("Global book sirf platform admin upload kar sakta hai.", 403, "forbidden")
    if scope == Book.SCHOOL and not access.is_school_admin(user):
        raise ScanError("School book sirf school admin upload kar sakta hai.", 403, "forbidden")
    subject, subject_name = _resolve_subject(user, scope, subject_id, (subject_name or "").strip())
    if scope != Book.GLOBAL:                          # plan ki had (global books ginti mein nahi)
        msg = billing.check_add_book(access.school_of(user))
        if msg:
            raise ScanError(msg, 403, "plan_limit")
    return Book.objects.create(
        owner=user, scope=scope, source=Book.SCAN, status=Book.DRAFT, title=title[:200],
        class_name=(class_name or "").strip()[:50], board=(board or "").strip()[:80],
        subject=subject, subject_name=subject_name[:100], page_count=0)


def _resolve_subject(user, scope, subject_id, subject_name):
    if scope == Book.GLOBAL:
        if not subject_name:
            raise ScanError("Subject ka naam likhein.", 400, "subject_required")
        return None, subject_name                      # har school mein isi naam se subject banta hai
    if subject_id not in (None, ""):
        try:
            sid = int(subject_id)
        except (TypeError, ValueError):
            raise ScanError("Subject galat hai.", 400, "bad_subject")
        subject = access.subjects_for(user).filter(pk=sid).first()
        if subject is None:
            raise ScanError("Subject nahi mila.", 404, "bad_subject")
        return subject, ""
    if not subject_name:
        raise ScanError("Subject chunein.", 400, "subject_required")
    subject = (access.subjects_for(user).filter(name__iexact=subject_name).order_by("pk").first()
               or Subject.objects.create(owner=user, name=subject_name[:100]))
    return subject, ""


# ---------------------------------------------------------------- pages
def _save_page(book, number, data, width, height):
    page = BookPage(book=book, number=number, width=width, height=height, size=len(data))
    page.image.save("p.webp", ContentFile(data), save=False)
    try:
        page.save()
    except Exception:
        page.image.delete(save=False)                 # row na bane to file bhi na rahe
        raise
    return page


def add_page(book, fileobj, number=None):
    """Ek naya page aakhir mein. number diya ho to wohi agla number hona chahiye (retry par duplicate nahi banta)."""
    data, w, h = to_webp(fileobj)                     # bhari kaam lock ke bahar
    with transaction.atomic():
        locked = Book.objects.select_for_update().get(pk=book.pk)
        _need_open(locked)
        current = locked.pages.aggregate(m=Max("number"))["m"] or 0
        if current >= max_pages():
            raise ScanError(f"Ek book mein zyada se zyada {max_pages()} pages ho sakte hain.", 409, "too_many_pages")
        if number is not None and int(number) != current + 1:
            raise ScanError(f"Agla page number {current + 1} hai (aap ne {number} bheja).", 409, "page_exists",
                            next_number=current + 1, page_count=current)
        page = _save_page(locked, current + 1, data, w, h)
        Book.objects.filter(pk=locked.pk).update(page_count=current + 1)
    book.page_count = current + 1
    return page


def get_page(book, number):
    page = book.pages.filter(number=number).first()
    if page is None:
        raise ScanError("Yeh page nahi mila.", 404, "not_found")
    return page


def replace_page(book, number, fileobj):
    """Usi number par nayi image (rotate / dobara photo). Number aur tarteeb wahi rehti hai."""
    data, w, h = to_webp(fileobj)
    with transaction.atomic():
        locked = Book.objects.select_for_update().get(pk=book.pk)
        page = get_page(locked, number)
        old = page.image.name
        page.image.save("p.webp", ContentFile(data), save=False)
        page.width, page.height, page.size = w, h, len(data)
        page.save()
    if old and old != page.image.name:
        page.image.storage.delete(old)
    return page


def delete_page(book, number):
    """Page hatao aur baqi pages ke number 1..N rakho."""
    with transaction.atomic():
        locked = Book.objects.select_for_update().get(pk=book.pk)
        _need_open(locked)
        page = get_page(locked, number)
        name = page.image.name
        page.delete()
        # do qadam mein (MySQL har row par unique check karta hai, seedha -1 se takrao ho sakta hai)
        locked.pages.filter(number__gt=number).update(number=F("number") + RENUMBER_OFFSET)
        locked.pages.filter(number__gt=RENUMBER_OFFSET).update(number=F("number") - RENUMBER_OFFSET - 1)
        count = locked.pages.count()
        Book.objects.filter(pk=locked.pk).update(page_count=count)
    if name:
        page.image.storage.delete(name)
    book.page_count = count
    return count


def reorder_pages(book, order):
    """order = pages ke maujooda numbers ki nayi tarteeb (har page ek dafa), maslan [3, 1, 2]. Naye number 1..N."""
    if not isinstance(order, (list, tuple)):
        raise ScanError("Tarteeb ki list bhejein.", 400, "bad_order")
    try:
        order = [int(n) for n in order]
    except (TypeError, ValueError):
        raise ScanError("Tarteeb mein sirf page numbers hon.", 400, "bad_order")
    with transaction.atomic():
        locked = Book.objects.select_for_update().get(pk=book.pk)
        _need_open(locked)
        existing = list(locked.pages.values_list("number", flat=True))
        if sorted(order) != sorted(existing):
            raise ScanError("Tarteeb mein har page ek dafa aur sirf maujooda pages hon.", 400, "bad_order")
        ids = dict(locked.pages.values_list("number", "pk"))
        for number in existing:                       # pehle door le jao, phir asli number do (unique na tootay)
            BookPage.objects.filter(pk=ids[number]).update(number=number + RENUMBER_OFFSET)
        for new_number, old_number in enumerate(order, 1):
            BookPage.objects.filter(pk=ids[old_number]).update(number=new_number)
    return len(order)


def finish(book):
    """Draft ko ready karo: kam az kam 1 page. Is ke baad book list mein aur sawal banane ke liye nazar aati hai."""
    with transaction.atomic():
        locked = Book.objects.select_for_update().get(pk=book.pk)
        count = locked.pages.count()
        if count < 1:
            raise ScanError("Book mein abhi koi page nahi. Pehle pages scan karein.", 409, "no_pages")
        locked.page_count, locked.status = count, Book.READY
        locked.save(update_fields=["page_count", "status"])
    book.page_count, book.status = count, Book.READY
    return book


# ---------------------------------------------------------------- serve / delete files
def image_etag(page):
    return '"' + hashlib.md5(f"{page.pk}:{page.image.name}".encode()).hexdigest() + '"'


def open_image(page):
    try:
        return page.image.open("rb")
    except (FileNotFoundError, ValueError, OSError):
        raise ScanError("Page ki image nahi mili.", 404, "not_found")


def delete_book_files(book):
    """Book ki PDF aur scan pages ki images storage se hatao (row delete se pehle bulayein)."""
    if book.file:
        book.file.delete(save=False)
    for page in book.pages.all():
        try:
            page.image.delete(save=False)
        except Exception:
            log.warning("page image hata nahi saka: %s", page.image.name)


def generate_block_reason(book):
    """Sawal banane se pehle: book tayyar hai? (Roman Urdu paigham ya None)"""
    if book.status != Book.READY:
        return "Yeh book abhi adhoori (draft) hai. Pehle pages poore karke 'Finish' karein."
    return None


# ---------------------------------------------------------------- JSON
def page_dict(page, url):
    return {"number": page.number, "width": page.width, "height": page.height, "size": page.size,
            "image_url": url}


def book_dict(book):
    return {"id": book.pk, "title": book.title, "scope": book.scope, "source": book.source,
            "status": book.status, "class_name": book.class_name, "board": book.board,
            "subject": book.display_subject, "page_count": book.page_count}


def drafts_for(user):
    """User ki apni adhoori scan books (taake app/web band hone ke baad bhi wapas jaa sake)."""
    return Book.objects.filter(owner=user, source=Book.SCAN, status=Book.DRAFT).order_by("-uploaded", "-id")


# ================================================================ request handlers (web aur API ke liye ek hi)
# Dono jagah ke views sirf login/token aur JSON ka lifafa sambhalte hain; asli kaam yahan hota hai.
def _scan_book(user, pk, manage):
    book = book_for_pages(user, pk) if manage else viewable_book(user, pk)
    if book.source != Book.SCAN:
        raise ScanError("Yeh PDF wali book hai, is ke pages nahi hain.", 400, "not_scan")
    return book


def limits():
    return {"max_pages": max_pages(), "max_page_mb": float(getattr(settings, "SCAN_MAX_PAGE_MB", 10)),
            "max_side": max_side()}


def create_from_data(user, data):
    """data: title, scope (optional), class_name, board, subject (id) ya subject_name."""
    book = create_draft(user, data.get("title"), scope=(data.get("scope") or "").strip() or None,
                        class_name=data.get("class_name", ""), board=data.get("board", ""),
                        subject_id=data.get("subject") or None, subject_name=data.get("subject_name", ""))
    return {"book": book_dict(book), **limits()}, 201


def drafts_payload(user):
    return {"drafts": [book_dict(b) for b in drafts_for(user)], **limits()}


def pages_payload(user, pk, url_for):
    book = _scan_book(user, pk, manage=False)
    pages = [page_dict(p, url_for(p.number)) for p in book.pages.all()]
    return {"book": book_dict(book), "pages": pages, "locked": structure_locked(book), **limits()}


def upload_page(user, pk, files, post, url_for):
    book = _scan_book(user, pk, manage=True)
    f = files.get("image")
    if f is None:
        raise ScanError("Image nahi mili. 'image' naam se file bhejein.", 400, "no_image")
    raw = (post.get("number") or "").strip()
    number = None
    if raw:
        try:
            number = int(raw)
        except ValueError:
            raise ScanError("Page number galat hai.", 400, "bad_number")
    page = add_page(book, f, number)
    return {"page": page_dict(page, url_for(page.number)), "book": book_dict(book)}, 201


def replace_from_request(user, pk, number, files, url_for):
    book = _scan_book(user, pk, manage=True)
    f = files.get("image")
    if f is None:
        raise ScanError("Image nahi mili. 'image' naam se file bhejein.", 400, "no_image")
    page = replace_page(book, number, f)
    return {"page": page_dict(page, url_for(page.number)), "book": book_dict(book)}, 200


def delete_from_request(user, pk, number):
    book = _scan_book(user, pk, manage=True)
    delete_page(book, number)
    return {"book": book_dict(book), "message": "Page hata diya gaya."}, 200


def reorder_from_data(user, pk, order, url_for):
    book = _scan_book(user, pk, manage=True)
    reorder_pages(book, order)
    return pages_payload(user, pk, url_for), 200


def finish_from_request(user, pk):
    book = _scan_book(user, pk, manage=True)
    finish(book)
    return {"book": book_dict(book), "message": f"Book tayyar hai ({book.page_count} pages)."}, 200


def serve_image(request, user, pk, number):
    """Page ki image: sirf jo book dekh sakta ho, public link nahi. ETag se dobara download bachta hai."""
    from django.http import FileResponse, HttpResponse
    book = _scan_book(user, pk, manage=False)
    page = get_page(book, number)
    etag = image_etag(page)
    if request.META.get("HTTP_IF_NONE_MATCH") == etag:
        resp = HttpResponse(status=304)
    else:
        resp = FileResponse(open_image(page), content_type="image/webp")
        resp["Content-Length"] = str(page.image.size)
    resp["ETag"] = etag
    resp["Cache-Control"] = "private, max-age=0, must-revalidate"
    resp["Vary"] = "Cookie, Authorization"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
