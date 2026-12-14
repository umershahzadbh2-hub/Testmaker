"""Scan pages ki images database se mil rahi hain? (Book Library Step 10: restore/deploy ke baad jaanch)

Database mein jis BookPage ki image file storage mein nahi, ya jis ready scan book ke pages ki tadad
page_count se alag hai, use batata hai. Kuch gum ho to CommandError (exit code 1).
"""
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from quiz.models import Book, BookPage


class Command(BaseCommand):
    help = "Check karo ke har scan page ki image maujood hai aur ready books ke page_count theek hain."

    def handle(self, *args, **opts):
        missing = [(p.book_id, p.number, p.image.name)
                   for p in BookPage.objects.only("book_id", "number", "image").iterator()
                   if not default_storage.exists(p.image.name)]
        for book_id, number, name in missing[:50]:
            self.stderr.write(f"gum image: book #{book_id} page {number} ({name})")
        wrong = [(b.pk, b.page_count, b.n) for b in
                 Book.objects.filter(source=Book.SCAN, status=Book.READY).annotate(n=Count("pages"))
                 if b.page_count != b.n]
        for pk, want, have in wrong[:50]:
            self.stderr.write(f"page_count alag: book #{pk} page_count={want}, asal pages={have}")
        total = BookPage.objects.count()
        if missing or wrong:
            raise CommandError(f"{len(missing)} gum image, {len(wrong)} books ka page_count alag ({total} pages jaanche).")
        self.stdout.write(f"Theek: {total} scan pages ki images maujood hain.")
