"""Quick Paper ke tests. Chalane ke liye: python manage.py test quiz.tests_quick"""
from unittest import mock

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import quick
from .models import Book, GenerationJob, Paper, Question, Subject


class SplitMarksTests(SimpleTestCase):
    def test_total_is_exact_for_every_value(self):
        for t in range(quick.MIN_MARKS, quick.MAX_MARKS + 1):
            counts, marks = quick.split_marks(t)
            self.assertEqual(sum(counts[k] * marks[k] for k in counts), t, t)
            self.assertTrue(all(n >= 0 for n in counts.values()), t)
            self.assertLessEqual(sum(counts.values()), 200, t)

    def test_fifty_marks(self):
        counts, _ = quick.split_marks(50)
        self.assertEqual(counts, {"MCQ": 15, "SHORT": 5, "LONG": 4})

    def test_duration_limits(self):
        self.assertEqual(quick.duration_for(5), 20)
        self.assertEqual(quick.duration_for(200), 180)


class QuickPaperViewTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("qp", password="x")
        self.client.login(username="qp", password="x")
        self.subject = Subject.objects.create(owner=self.u, name="English")

    def _book(self):
        return Book.objects.create(owner=self.u, subject=self.subject, title="Eng 5", file="books/x.pdf", page_count=10)

    def test_no_books_redirects_to_books(self):
        r = self.client.get(reverse("quick_paper"))
        self.assertRedirects(r, reverse("book_list"), fetch_redirect_response=False)

    def test_form_opens_and_preselects_only_book(self):
        b = self._book()
        r = self.client.get(reverse("quick_paper"))
        self.assertContains(r, "Paper banao")
        self.assertContains(r, f'value="{b.pk}" selected')

    def test_post_creates_quick_job_and_starts_it(self):
        b = self._book()
        with mock.patch("quiz.services.start_job", return_value=True) as sj:
            r = self.client.post(reverse("quick_paper"), {
                "book": b.pk, "total_marks": 50, "language": "same", "difficulty": "mixed"})
        job = GenerationJob.objects.get()
        self.assertRedirects(r, reverse("job_detail", args=[job.pk]), fetch_redirect_response=False)
        sj.assert_called_once_with(job.pk)
        self.assertTrue(job.params["quick"])
        self.assertEqual(job.params["total_marks"], 50)
        self.assertEqual(job.params["counts"], {"MCQ": 15, "SHORT": 5, "LONG": 4})
        self.assertEqual(job.owner, self.u)

    def test_too_few_marks_shows_error_and_no_job(self):
        b = self._book()
        r = self.client.post(reverse("quick_paper"), {
            "book": b.pk, "total_marks": 2, "language": "same", "difficulty": "mixed"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "kam az kam")
        self.assertEqual(GenerationJob.objects.count(), 0)


class QuickFinishTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("qf", password="x")
        self.client.login(username="qf", password="x")
        self.subject = Subject.objects.create(owner=self.u, name="English")
        self.book = Book.objects.create(owner=self.u, subject=self.subject, title="Eng 5", file="books/x.pdf", page_count=10)

    def _job(self, quick_flag=True, n=3):
        params = {"total_marks": 20, "quick": True} if quick_flag else {"total_marks": 20}
        job = GenerationJob.objects.create(owner=self.u, book=self.book, params=params, status=GenerationJob.DONE)
        for i in range(n):
            Question.objects.create(owner=self.u, subject=self.subject, text=f"Q{i}", marks=1,
                                    book=self.book, generation=job, approved=False)
        return job

    def test_finish_approves_and_creates_paper(self):
        job = self._job()
        r = self.client.post(reverse("quick_finish", args=[job.pk]))
        paper = Paper.objects.get()
        self.assertRedirects(r, reverse("paper_edit", args=[paper.pk]), fetch_redirect_response=False)
        self.assertEqual(paper.questions.count(), 3)
        self.assertEqual(job.questions.filter(approved=False).count(), 0)
        self.assertEqual(paper.title, "Eng 5 - 20 marks Test")
        self.assertEqual(paper.source_job_id, job.pk)

    def test_second_click_does_not_make_second_paper(self):
        job = self._job()
        self.client.post(reverse("quick_finish", args=[job.pk]))
        r = self.client.post(reverse("quick_finish", args=[job.pk]))
        self.assertEqual(Paper.objects.count(), 1)
        self.assertEqual(r.status_code, 302)

    def test_no_questions_makes_no_paper(self):
        job = self._job(n=0)
        self.client.post(reverse("quick_finish", args=[job.pk]))
        self.assertEqual(Paper.objects.count(), 0)

    def test_non_quick_job_is_404(self):
        job = self._job(quick_flag=False)
        self.assertEqual(self.client.post(reverse("quick_finish", args=[job.pk])).status_code, 404)

    def test_other_users_job_is_404(self):
        job = self._job()
        other = User.objects.create_user("other", password="x")
        self.client.login(username="other", password="x")
        self.assertEqual(self.client.post(reverse("quick_finish", args=[job.pk])).status_code, 404)

    def test_get_not_allowed(self):
        job = self._job()
        self.assertEqual(self.client.get(reverse("quick_finish", args=[job.pk])).status_code, 405)
