from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from . import access
from .forms import BookForm
from .models import Book, BookPage, Subject


class BookLibraryModelTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.admin = U.objects.create_user("platform", password="x", is_staff=True)
        self.teacher = U.objects.create_user("teacher", password="x")
        access.ensure_profile(self.admin)
        access.ensure_profile(self.teacher)

    def _global(self, **kw):
        return Book.objects.create(owner=self.admin, title="Physics 9", scope=Book.GLOBAL,
                                   subject_name="Physics", **kw)

    def test_defaults(self):
        s = Subject.objects.create(owner=self.teacher, name="Maths")
        b = Book.objects.create(owner=self.teacher, subject=s, title="M", file="books/m.pdf")
        self.assertEqual((b.scope, b.source, b.status), ("school", "pdf", "ready"))
        self.assertEqual(b.display_subject, "Maths")
        self.assertEqual(b.subject_for(self.teacher), s)

    def test_global_book_uses_users_school_subject(self):
        b = self._global()
        first = b.subject_for(self.teacher)
        self.assertEqual(first.owner, self.teacher)
        self.assertEqual(first.name, "Physics")
        self.assertEqual(b.subject_for(self.teacher), first)
        self.assertEqual(Subject.objects.count(), 1)

    def test_existing_subject_matched_ignoring_case(self):
        s = Subject.objects.create(owner=self.teacher, name="physics")
        self.assertEqual(self._global().subject_for(self.teacher), s)

    def test_page_number_unique_in_book(self):
        b = self._global(source=Book.SCAN, status=Book.DRAFT)
        BookPage.objects.create(book=b, number=1, image="book_pages/a.webp")
        with self.assertRaises(IntegrityError), transaction.atomic():
            BookPage.objects.create(book=b, number=1, image="book_pages/b.webp")

    def test_upload_form_still_requires_subject_and_file(self):
        form = BookForm({"title": "T"}, {}, user=self.teacher)
        self.assertFalse(form.is_valid())
        self.assertIn("subject", form.errors)
        self.assertIn("file", form.errors)
