"""Quick Paper API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_quick"""
import json
from unittest import mock

from django.urls import reverse

from .models import GenerationJob, Paper, Question
from .tests_api_auth import auth
from .tests_api_jobs import START, JobBase


class QuickApiTests(JobBase):
    def start(self, **over):
        body = {"book": self.book.pk, "total_marks": 50, **over}
        with mock.patch(START, return_value=True):
            return self.client.post(reverse("api_teacher_quick"), data=json.dumps(body),
                                    content_type="application/json", **auth(self.a))

    def test_get_lists_only_own_school_books(self):
        r = self.client.get(reverse("api_teacher_quick"), **auth(self.a))
        self.assertEqual([b["id"] for b in r.json()["books"]], [self.book.pk])

    def test_start_and_double_tap(self):
        r = self.start()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["job"]["quick"])
        self.assertEqual(r.json()["job"]["params"]["total_marks"], 50)
        self.assertTrue(self.start().json()["duplicate"])
        self.assertEqual(GenerationJob.objects.count(), 1)

    def test_other_school_book_rejected(self):
        self.assertEqual(self.start(book=self.other_book.pk).status_code, 400)
        self.assertFalse(GenerationJob.objects.exists())

    def test_finish_once(self):
        job = self.job(params={"quick": True, "total_marks": 5})
        Question.objects.create(owner=self.ali, subject=self.book.subject, book=self.book, generation=job,
                                qtype="SHORT", text="Q?", marks=5, approved=False)
        url = reverse("api_teacher_quick_finish", args=[job.pk])
        self.assertEqual(self.client.post(url, **auth(self.a)).status_code, 201)
        self.assertEqual(self.client.post(url, **auth(self.a)).status_code, 200)
        self.assertEqual(Paper.objects.count(), 1)
        self.assertFalse(job.questions.filter(approved=False).exists())

    def test_finish_refused(self):
        for job, code in ((self.job(params={}), 400),
                          (self.job(params={"quick": True}), 400),
                          (self.job(params={"quick": True}, status=GenerationJob.RUNNING), 409)):
            r = self.client.post(reverse("api_teacher_quick_finish", args=[job.pk]), **auth(self.a))
            self.assertEqual(r.status_code, code, r.content)


class WizardMakePaperTests(JobBase):
    """App ka Paper wizard: generate + make_paper, phir quick-finish se ek tap mein paper."""

    def test_make_paper_flag_enables_finish(self):
        body = {"n_mcq": 2, "marks_mcq": 1, "n_short": 0, "n_long": 0, "scope": "whole", "make_paper": True}
        with mock.patch(START, return_value=True):
            r = self.client.post(reverse("api_teacher_generate", args=[self.book.pk]), data=json.dumps(body),
                                 content_type="application/json", **auth(self.a))
        self.assertEqual(r.status_code, 201, r.content)
        job = r.json()["job"]
        self.assertTrue(job["quick"])
        self.assertTrue(job["params"].get("make_paper"))

    def test_plain_generate_is_not_finishable(self):
        body = {"n_mcq": 2, "marks_mcq": 1, "n_short": 0, "n_long": 0, "scope": "whole"}
        with mock.patch(START, return_value=True):
            r = self.client.post(reverse("api_teacher_generate", args=[self.book.pk]), data=json.dumps(body),
                                 content_type="application/json", **auth(self.a))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertFalse(r.json()["job"]["quick"])
