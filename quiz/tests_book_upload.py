"""Book Library Step 4: teacher ka PDF upload aur tabs. Chalane ke liye: python manage.py test quiz.tests_book_upload"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from . import access, quick
from .models import Book, GenerationJob, Question, Subject
from .tests_api_library import pdf_bytes
from .tests_book_access import AccessBase


class TeacherUploadTests(AccessBase):
    def upload(self, client, data=None, **extra):
        f = SimpleUploadedFile("b.pdf", data or pdf_bytes(3), content_type="application/pdf")
        post = {"subject": Subject.objects.get(owner=self.ali).pk, "title": "Naya", "class_name": "7", "file": f}
        post.update(extra)
        return client.post(reverse("book_list"), post)

    def test_teacher_upload_is_personal(self):
        r = self.upload(self.web("sana"))
        b = Book.objects.get(title="Naya")
        self.assertRedirects(r, reverse("book_detail", args=[b.pk]))
        self.assertEqual((b.scope, b.owner, b.page_count, b.class_name), ("personal", self.sana, 3, "7"))

    def test_admin_upload_is_school(self):
        self.upload(self.web("ali"))
        self.assertEqual(Book.objects.get(title="Naya").scope, Book.SCHOOL)

    def test_other_teacher_cannot_see_it(self):
        self.upload(self.web("sana"))
        self.make_teacher("ali", "omar")
        omar = self.web("omar")
        self.assertNotContains(omar.get(reverse("book_list"), {"tab": "mine"}), "Naya")
        b = Book.objects.get(title="Naya")
        self.assertEqual(omar.get(reverse("book_detail", args=[b.pk])).status_code, 404)

    def test_pdf_checks_still_apply(self):
        web = self.web("sana")
        self.assertContains(self.upload(web, b"not a pdf"), "asli PDF file nahi")
        self.assertContains(self.upload(web, pdf_bytes(password="x")), "password-protected")
        self.assertFalse(Book.objects.filter(title="Naya").exists())

    def test_tabs_and_filters(self):
        web = self.web("sana")

        def titles(**params):
            return {b.title for b in web.get(reverse("book_list"), params).context["items"]}

        self.assertEqual(titles(tab="global"), {"Global"})
        self.assertEqual(titles(tab="school"), {"A school"})
        self.assertEqual(titles(tab="mine"), {"Sana meri"})
        self.assertEqual(titles(tab="global", subject="bio"), {"Global"})
        self.assertEqual(titles(tab="school", subject="Bio", q="school"), {"A school"})
        self.assertEqual(titles(tab="school", **{"class": "12"}), set())

    @override_settings(AI_KEY_PRECHECK=False)
    def test_teacher_makes_paper_from_all_three(self):
        web = self.web("sana")
        for book in (self.glob, self.school_a, self.mine):
            r = web.post(reverse("book_generate", args=[book.pk]), {
                "n_mcq": 0, "marks_mcq": 1, "n_short": 1, "marks_short": 3, "n_long": 0, "marks_long": 5,
                "scope": "whole", "language": "same", "difficulty": "mixed"})
            self.assertEqual(r.status_code, 302, book.title)
            job = GenerationJob.objects.get(book=book, owner=self.sana)
            Question.objects.create(owner=self.sana, subject=book.subject_for(self.sana), book=book,
                                    generation=job, qtype=Question.SHORT, text=f"Q {book.title}", marks=3)
            paper, _ = quick.finish(job, self.sana)
            self.assertEqual(access.school_of(paper.subject.owner), access.school_of(self.sana))
            self.assertEqual(paper.questions.count(), 1)
