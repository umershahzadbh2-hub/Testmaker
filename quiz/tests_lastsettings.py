"""Pichli settings yaad rakhne ke tests. Chalane ke liye: python manage.py test quiz.tests_lastsettings"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import lastsettings
from .forms import GenerateForm, QuickPaperForm
from .models import Book, GenerationJob, Subject
from .tests_api_auth import ApiTestBase, auth


def params(mcq=20, short=4, long_=1, language="urdu", difficulty="hard", quick=False, total=None, marks=(1, 3, 5)):
    counts = {"MCQ": mcq, "SHORT": short, "LONG": long_}
    m = dict(zip(("MCQ", "SHORT", "LONG"), marks))
    p = {"counts": counts, "marks": m, "language": language, "difficulty": difficulty,
         "total_marks": total if total is not None else sum(counts[k] * m[k] for k in counts)}
    if quick:
        p["quick"] = True
    return p


class LastSettingsBase(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("ls", password="x")
        self.client.login(username="ls", password="x")
        self.subject = Subject.objects.create(owner=self.u, name="English")
        self.book = Book.objects.create(owner=self.u, subject=self.subject, title="Eng 5",
                                        file="books/x.pdf", page_count=10)

    def job(self, p, status=GenerationJob.DONE, owner=None):
        return GenerationJob.objects.create(owner=owner or self.u, book=self.book, params=p, status=status)


class GenerateDefaultsTests(LastSettingsBase):
    def test_nothing_remembered_for_new_user(self):
        self.assertEqual(lastsettings.generate_defaults(self.u), {})
        form = GenerateForm(book=self.book, user=self.u)
        self.assertEqual(form.initial["n_mcq"], 10)
        self.assertFalse(form.remembered)

    def test_last_done_job_is_used(self):
        self.job(params(mcq=5))
        self.job(params(mcq=20, short=4, long_=1, language="urdu", difficulty="hard"))
        d = lastsettings.generate_defaults(self.u)
        self.assertEqual(d, {"n_mcq": 20, "marks_mcq": 1, "n_short": 4, "marks_short": 3,
                             "n_long": 1, "marks_long": 5, "language": "urdu", "difficulty": "hard"})
        form = GenerateForm(book=self.book, user=self.u)
        self.assertEqual((form.initial["n_mcq"], form.initial["language"]), (20, "urdu"))
        self.assertEqual(form.initial["scope"], "whole")          # hissa yaad nahi rakha jata
        self.assertTrue(form.remembered)

    def test_failed_and_cancelled_jobs_are_ignored(self):
        self.job(params(mcq=7))
        self.job(params(mcq=99), status=GenerationJob.FAILED)
        self.job(params(mcq=98), status=GenerationJob.CANCELLED)
        self.assertEqual(lastsettings.generate_defaults(self.u)["n_mcq"], 7)

    def test_other_users_jobs_are_ignored(self):
        other = User.objects.create_user("other", password="x")
        self.job(params(mcq=33), owner=other)
        self.assertEqual(lastsettings.generate_defaults(self.u), {})

    def test_bad_values_are_skipped(self):
        self.job(params(mcq=3, short=0, long_=0, language="klingon", difficulty="??", marks=(0, 0, 0)))
        d = lastsettings.generate_defaults(self.u)
        self.assertEqual(d, {"n_mcq": 3, "n_short": 0, "n_long": 0})   # marks 0 aur ghalat zaban shamil nahi
        form = GenerateForm(book=self.book, user=self.u)
        self.assertEqual((form.initial["marks_mcq"], form.initial["language"]), (1, "same"))

    def test_all_zero_counts_not_remembered(self):
        self.job(params(mcq=0, short=0, long_=0))
        self.assertEqual(lastsettings.generate_defaults(self.u), {})

    def test_book_page_shows_remembered_values(self):
        self.job(params(mcq=20))
        r = self.client.get(reverse("book_detail", args=[self.book.pk]))
        self.assertContains(r, "Pichli dafa ki settings lag gayi hain")
        self.assertContains(r, 'name="n_mcq" id="n_mcq" min="0" value="20"')

    def test_book_page_without_history_has_no_note(self):
        r = self.client.get(reverse("book_detail", args=[self.book.pk]))
        self.assertNotContains(r, "Pichli dafa ki settings")


class QuickDefaultsTests(LastSettingsBase):
    def test_quick_form_uses_last_quick_marks_and_options(self):
        self.job(params(quick=True, total=40, language="english", difficulty="easy"))
        self.job(params(quick=False, total=75, language="english", difficulty="easy"))
        d = lastsettings.quick_defaults(self.u)
        self.assertEqual(d["total_marks"], 40)                      # akhri Quick ke marks
        form = QuickPaperForm(user=self.u)
        self.assertEqual((form.initial["total_marks"], form.initial["language"]), (40, "english"))

    def test_falls_back_to_any_job_marks_then_default(self):
        self.assertEqual(QuickPaperForm(user=self.u).initial["total_marks"], 50)
        self.job(params(quick=False, total=75))
        self.assertEqual(QuickPaperForm(user=self.u).initial["total_marks"], 75)

    def test_out_of_range_marks_ignored(self):
        self.job(params(quick=True, total=999))
        self.assertEqual(QuickPaperForm(user=self.u).initial["total_marks"], 50)


class DashboardApiTests(ApiTestBase):
    def test_dashboard_has_last_settings(self):
        tok = self.register("sana2", "School X")["token"]
        user = User.objects.get(username="sana2")
        subject = Subject.objects.create(owner=user, name="Bio")
        book = Book.objects.create(owner=user, subject=subject, title="B", file="books/x.pdf", page_count=5)
        r = self.client.get(reverse("api_teacher_dashboard"), **auth(tok))
        self.assertEqual(r.json()["last_settings"], {})
        GenerationJob.objects.create(owner=user, book=book, params=params(mcq=12), status=GenerationJob.DONE)
        r = self.client.get(reverse("api_teacher_dashboard"), **auth(tok))
        self.assertEqual(r.json()["last_settings"]["n_mcq"], 12)
