"""Book Library Step 3: platform admin ka Global Library page. Chalane ke liye: python manage.py test quiz.tests_book_global"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from .models import Book, GenerationJob
from .tests_book_access import AccessBase
from .tests_api_library import pdf_bytes


class GlobalLibraryTests(AccessBase):
    """AccessBase mein bilal platform admin (is_staff) hai, ali aam school admin, sana teacher."""

    def upload(self, client, **extra):
        data = {"title": "Physics 9", "subject_name": "Physics", "class_name": "9", "board": "Lahore",
                "status": "ready", "file": SimpleUploadedFile("p.pdf", pdf_bytes(4), content_type="application/pdf")}
        data.update(extra)
        return client.post(reverse("library_list"), data)

    def test_ready_upload_visible_in_every_school(self):
        r = self.upload(self.web("bilal"))
        b = Book.objects.get(title="Physics 9")
        self.assertRedirects(r, reverse("book_chapters", args=[b.pk]))
        self.assertEqual((b.scope, b.status, b.subject_id, b.page_count), ("global", "ready", None, 4))
        for user in (self.ali, self.sana, self.bilal):
            self.assertIn("Physics 9", self.titles(user))

    def test_draft_hidden_until_published(self):
        admin = self.web("bilal")
        self.upload(admin, status="draft")
        b = Book.objects.get(title="Physics 9")
        self.assertNotIn("Physics 9", self.titles(self.sana))
        r = admin.post(reverse("library_edit", args=[b.pk]),
                       {"title": "Physics 9", "subject_name": "Physics", "status": "ready"})
        self.assertRedirects(r, reverse("library_list"))
        self.assertIn("Physics 9", self.titles(self.sana))

    def test_others_get_403(self):
        for user in ("ali", "sana"):
            web = self.web(user)
            self.assertEqual(web.get(reverse("library_list")).status_code, 403)
            self.assertEqual(self.upload(web).status_code, 403)
            self.assertEqual(web.get(reverse("library_edit", args=[self.glob.pk])).status_code, 403)
            self.assertEqual(web.post(reverse("library_delete", args=[self.glob.pk])).status_code, 403)
        self.assertFalse(Book.objects.filter(title="Physics 9").exists())

    def test_fake_pdf_rejected(self):
        r = self.upload(self.web("bilal"), file=SimpleUploadedFile("p.pdf", b"hello"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Book.objects.filter(title="Physics 9").exists())

    def test_filters(self):
        web = self.web("bilal")
        self.upload(web)
        self.upload(web, title="Maths 10", subject_name="Maths", class_name="10", board="Sindh")
        r = web.get(reverse("library_list"), {"class": "10", "board": "Sindh", "subject": "Maths"})
        self.assertEqual([b.title for b in r.context["items"]], ["Maths 10"])

    def test_school_books_not_editable_here(self):
        self.assertEqual(self.web("bilal").get(reverse("library_edit", args=[self.school_a.pk])).status_code, 404)

    def test_delete_blocked_while_job_runs(self):
        GenerationJob.objects.create(owner=self.ali, book=self.glob, status=GenerationJob.QUEUED)
        web = self.web("bilal")
        web.post(reverse("library_delete", args=[self.glob.pk]))
        self.assertTrue(Book.objects.filter(pk=self.glob.pk).exists())
        self.assertEqual(self.delete("api_teacher_book", self.b, [self.glob.pk]).status_code, 409)

    def test_delete(self):
        r = self.web("bilal").post(reverse("library_delete", args=[self.glob.pk]))
        self.assertRedirects(r, reverse("library_list"))
        self.assertFalse(Book.objects.filter(pk=self.glob.pk).exists())
