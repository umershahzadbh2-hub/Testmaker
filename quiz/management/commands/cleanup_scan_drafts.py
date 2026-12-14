"""Adhoori scan books aur bina rishte ki image files ki safai (Book Library Step 10).

- Draft scan book jis par SCAN_DRAFT_DAYS (default 14) din se koi kaam nahi hua (na banne ke baad, na koi page aaya):
  book + us ke pages ki images dono hat jate hain. Ready books, PDF books aur taza drafts ko haath nahi lagta.
- media/book_pages mein woh file jis ka koi BookPage row nahi aur SCAN_ORPHAN_HOURS (default 24) se purani hai: hat jati hai.
  Khali folder bhi.
Chalane se pehle dekhne ke liye: python manage.py cleanup_scan_drafts --dry-run
"""
from datetime import datetime, timedelta, timezone as dt_timezone

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils import timezone

from quiz import scans
from quiz.models import Book, BookPage

ROOT = "book_pages"


def _modified(storage, name):
    try:
        m = storage.get_modified_time(name)
    except (NotImplementedError, OSError, ValueError):
        return None
    if timezone.is_naive(m):
        m = timezone.make_aware(m, dt_timezone.utc)
    return m


def last_activity(book):
    """Draft par aakhri kaam: book banne ka waqt ya sab se naye page ki file ka waqt, jo bhi baad ka ho."""
    latest = book.uploaded
    for page in book.pages.all():
        m = _modified(page.image.storage, page.image.name)
        if m and m > latest:
            latest = m
    return latest


def stale_drafts(days):
    cutoff = timezone.now() - timedelta(days=days)
    drafts = Book.objects.filter(source=Book.SCAN, status=Book.DRAFT, uploaded__lt=cutoff)
    return [b for b in drafts if last_activity(b) < cutoff]


def orphan_files(hours):
    """(name, size) un files ki jin ka koi BookPage nahi aur jo `hours` se purani hain."""
    known = set(BookPage.objects.values_list("image", flat=True))
    cutoff = timezone.now() - timedelta(hours=hours)
    found = []

    def walk(folder):
        try:
            dirs, files = default_storage.listdir(folder)
        except (FileNotFoundError, NotADirectoryError):
            return
        for d in dirs:
            walk(f"{folder}/{d}")
        for f in files:
            name = f"{folder}/{f}"
            if name in known:
                continue
            m = _modified(default_storage, name)
            if m is not None and m < cutoff:
                found.append((name, default_storage.size(name)))
    walk(ROOT)
    return found


def prune_empty_dirs():
    """Khali book folders hatao (sirf FileSystemStorage par; baqi storages mein folder hote hi nahi)."""
    import os
    try:
        root = default_storage.path(ROOT)
    except NotImplementedError:
        return 0
    removed = 0
    if not os.path.isdir(root):
        return 0
    for name in os.listdir(root):
        path = os.path.join(root, name)
        if os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)
            removed += 1
    return removed


class Command(BaseCommand):
    help = "Purani adhoori scan books aur bina rishte ki scan images hatao."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None, help="draft kitne din purana ho (default settings.SCAN_DRAFT_DAYS)")
        parser.add_argument("--orphan-hours", type=int, default=None, help="bina rishte ki file kitni purani (default settings.SCAN_ORPHAN_HOURS)")
        parser.add_argument("--dry-run", action="store_true", help="sirf dikhao, kuch hatao mat")

    def handle(self, *args, **opts):
        days = opts["days"] if opts["days"] is not None else getattr(settings, "SCAN_DRAFT_DAYS", 14)
        hours = opts["orphan_hours"] if opts["orphan_hours"] is not None else getattr(settings, "SCAN_ORPHAN_HOURS", 24)
        dry = opts["dry_run"]
        tag = "[dry-run] " if dry else ""

        drafts = stale_drafts(days)
        for book in drafts:
            self.stdout.write(f"{tag}draft hataya: #{book.pk} {book.title!r} ({book.pages.count()} pages)")
            if not dry:
                scans.delete_book_files(book)
                book.delete()

        orphans = orphan_files(hours)         # drafts ke baad dekhein: unki files ab orphan nahi, hat chuki hain
        for name, size in orphans:
            self.stdout.write(f"{tag}bina rishte ki file: {name} ({size} bytes)")
            if not dry:
                try:
                    default_storage.delete(name)
                except Exception as e:
                    self.stderr.write(f"hata nahi saki: {name} ({e})")
        folders = 0 if dry else prune_empty_dirs()
        self.stdout.write(f"{tag}{len(drafts)} draft, {len(orphans)} bina rishte ki file, {folders} khali folder.")
