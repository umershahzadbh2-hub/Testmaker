"""Book Library Step 10: kitab ya page row mit jaye (admin, user delete, cascade) to us ki file bhi mite.

Web aur app ke delete views pehle se scans.delete_book_files bulate hain; yeh signals baqi raston (Django admin,
user/school ka cascade delete) ko dhakte hain, taake storage mein bina rishte ki scan images na bachen.
Fail hone ki surat mein file hatai nahi jati (transaction rollback ho to file mehfooz rahe): on_commit.
"""
import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Book, BookPage

log = logging.getLogger(__name__)


def _remove_later(storage, name):
    if not name:
        return

    def remove():
        try:
            storage.delete(name)
        except Exception:
            log.warning("file hata nahi saki: %s", name)
    transaction.on_commit(remove)


@receiver(post_delete, sender=BookPage, dispatch_uid="quiz_bookpage_files")
def bookpage_deleted(sender, instance, **kwargs):
    _remove_later(instance.image.storage, instance.image.name)


@receiver(post_delete, sender=Book, dispatch_uid="quiz_book_files")
def book_deleted(sender, instance, **kwargs):
    _remove_later(instance.file.storage, instance.file.name)
