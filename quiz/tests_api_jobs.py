"""Phase T6-A: sawal generate + jobs API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_jobs

AI/background thread yahan kabhi nahi chalta: services.start_job ko mock kiya jata hai."""
import json
from unittest import mock

from django.test import Client, override_settings
from django.urls import reverse

from . import services
from .models import Book, Chapter, GenerationJob, Question, Subject
from .tests_api_auth import PW, auth
from .tests_api_library import LibraryBase

START = "quiz.services.start_job"


class JobBase(LibraryBase):
    def setUp(self):
        super().setUp()
        sub = Subject.objects.create(owner=self.ali, name="Bio")
        self.book = Book.objects.create(owner=self.ali, subject=sub, title="Biology", file="books/x.pdf", page_count=20)
        self.c1 = Chapter.objects.create(book=self.book, title="Chapter 1", start_page=1, end_page=5, order=1)
        self.c2 = Chapter.objects.create(book=self.book, title="Chapter 2", start_page=6, end_page=10, order=2)
        self.c3 = Chapter.objects.create(book=self.book, title="Chapter 3", start_page=11, end_page=20, order=3)
        osub = Subject.objects.create(owner=self.bilal, name="Chem")
        self.other_book = Book.objects.create(owner=self.bilal, subject=osub, title="Chem book", file="books/y.pdf", page_count=10)

    def gen(self, token, book=None, **over):
        body = {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3, "n_long": 2, "marks_long": 5,
                "language": "same", "difficulty": "mixed", "scope": "whole"}
        body.update(over)
        return self.client.post(reverse("api_teacher_generate", args=[(book or self.book).pk]),
                                data=json.dumps(body), content_type="application/json", **auth(token))

    def job(self, owner=None, status=GenerationJob.DONE, book=None, **kw):
        return GenerationJob.objects.create(owner=owner or self.ali, book=book or self.book, status=status, **kw)

    def get(self, name, token, args=None, **params):
        return self.client.get(reverse(name, args=args), params, **auth(token))

    def act(self, name, token, pk):
        return self.client.post(reverse(name, args=[pk]), **auth(token))


class GenerateTests(JobBase):
    def test_chapter2_exact_counts_marks_and_starts(self):
        with mock.patch(START, return_value=True) as m:
            r = self.gen(self.a, scope="selected", chapters=[self.c2.pk])
        self.assertEqual(r.status_code, 201, r.content)
        body = r.json()
        self.assertTrue(body["started"])
        self.assertFalse(body["duplicate"])
        job = GenerationJob.objects.get()
        m.assert_called_once_with(job.pk)
        p = job.params
        self.assertEqual(p["counts"], {"MCQ": 10, "SHORT": 5, "LONG": 2})
        self.assertEqual(p["marks"], {"MCQ": 1, "SHORT": 3, "LONG": 5})
        self.assertEqual((p["total_questions"], p["total_marks"]), (17, 35))
        self.assertEqual(p["chapter_ids"], [self.c2.pk])
        self.assertEqual([(x["title"], x["start"], x["end"]) for x in p["ranges"]], [("Chapter 2", 6, 10)])
        d = body["job"]
        self.assertEqual((d["id"], d["status"], d["params"]["total_questions"], d["params"]["total_marks"]),
                         (job.pk, "queued", 17, 35))
        self.assertEqual(d["params"]["ranges"][0]["title"], "Chapter 2")

    def test_scopes(self):
        cases = [
            (dict(scope="whole"), ["Chapter 1", "Chapter 2", "Chapter 3"]),
            (dict(scope="first_half"), ["Chapter 1", "Chapter 2"]),
            (dict(scope="second_half"), ["Chapter 3"]),
            (dict(scope="pages", page_from=3, page_to=8), ["Pages 3-8"]),
        ]
        for i, (over, titles) in enumerate(cases):
            with mock.patch(START, return_value=True):
                r = self.gen(self.a, n_mcq=10 + i, **over)            # har dafa alag, taake duplicate na ho
            self.assertEqual(r.status_code, 201, (over, r.content))
            self.assertEqual([x["title"] for x in r.json()["job"]["params"]["ranges"]], titles)

    def test_defaults_for_language_difficulty_scope(self):
        body = {"n_mcq": 3, "marks_mcq": 1}
        with mock.patch(START, return_value=True):
            r = self.client.post(reverse("api_teacher_generate", args=[self.book.pk]), data=json.dumps(body),
                                 content_type="application/json", **auth(self.a))
        self.assertEqual(r.status_code, 201, r.content)
        p = GenerationJob.objects.get().params
        self.assertEqual((p["language"], p["difficulty"], p["scope"]), ("same", "mixed", "whole"))

    def test_validation_errors_are_clear_and_create_nothing(self):
        other_chapter = Chapter.objects.create(book=self.other_book, title="X", start_page=1, end_page=2, order=1)
        cases = [
            (dict(n_mcq=0, n_short=0, n_long=0), "Kam az kam ek qisam"),
            (dict(marks_mcq=None), "MCQ ke number"),
            (dict(n_mcq="abc"), "MCQ ki tadad sahi number"),
            (dict(n_mcq=-1), "0 ya is se zyada"),
            (dict(language="klingon"), "Zaban"),
            (dict(scope="pages", page_from=5, page_to=99), "darmiyan"),
            (dict(scope="pages"), "Page range"),
            (dict(scope="selected", chapters=[]), "Kam az kam ek chapter"),
            (dict(scope="selected", chapters=[other_chapter.pk]), "Chapters"),
        ]
        with mock.patch(START, return_value=True) as m:
            for over, expect in cases:
                r = self.gen(self.a, **over)
                self.assertEqual(r.status_code, 400, (over, r.content))
                self.assertFalse(r.json()["ok"])
                self.assertIn(expect, r.json()["error"], over)
        m.assert_not_called()
        self.assertEqual(GenerationJob.objects.count(), 0)

    @override_settings(MAX_QUESTIONS_PER_JOB=10)
    def test_too_many_questions(self):
        r = self.gen(self.a)                                   # 17 sawal
        self.assertEqual(r.status_code, 400)
        self.assertIn("zyada se zyada 10", r.json()["error"])
        self.assertEqual(GenerationJob.objects.count(), 0)

    def test_selected_scope_on_book_without_chapters(self):
        bare = Book.objects.create(owner=self.ali, subject=self.book.subject, title="Bare", file="books/z.pdf", page_count=8)
        r = self.gen(self.a, book=bare, scope="selected", chapters=[1])
        self.assertEqual(r.status_code, 400)

    @override_settings(MAX_JOBS_PER_DAY=2)
    def test_daily_limit(self):
        with mock.patch(START, return_value=True) as m:
            self.assertEqual(self.gen(self.a, n_mcq=1).status_code, 201)
            r2 = self.gen(self.a, n_mcq=2)
            self.assertEqual(r2.status_code, 201)
            self.assertEqual(r2.json()["jobs_left"], 0)
            r3 = self.gen(self.a, n_mcq=3)
        self.assertEqual(r3.status_code, 429)
        self.assertEqual(r3.json()["code"], "daily_limit")
        self.assertIn("2", r3.json()["error"])
        self.assertEqual(GenerationJob.objects.count(), 2)
        self.assertEqual(m.call_count, 2)
        self.assertEqual(self.get("api_teacher_dashboard", self.a).json()["jobs_left"], 0)

    @override_settings(MAX_JOBS_PER_DAY=1)
    def test_limit_is_per_user(self):
        with mock.patch(START, return_value=True):
            self.assertEqual(self.gen(self.a).status_code, 201)
            self.assertEqual(self.gen(self.t).status_code, 201)          # sana ki apni had

    def test_double_tap_returns_same_job(self):
        with mock.patch(START, return_value=True) as m:
            r1 = self.gen(self.a)
            r2 = self.gen(self.a)
            r3 = self.gen(self.a, n_mcq=11)                              # alag request: nayi job
        self.assertEqual((r1.status_code, r2.status_code, r3.status_code), (201, 200, 201))
        self.assertTrue(r2.json()["duplicate"])
        self.assertEqual(r1.json()["job"]["id"], r2.json()["job"]["id"])
        self.assertNotEqual(r1.json()["job"]["id"], r3.json()["job"]["id"])
        self.assertEqual(GenerationJob.objects.count(), 2)
        self.assertEqual(m.call_count, 2)

    def test_teacher_can_generate_other_school_cannot(self):
        with mock.patch(START, return_value=True):
            r = self.gen(self.t)
            self.assertEqual(r.status_code, 201)
            self.assertEqual(GenerationJob.objects.get().owner, self.sana)
            rb = self.gen(self.b)                                         # School B, School A ki book
        self.assertEqual(rb.status_code, 404)
        self.assertEqual(GenerationJob.objects.count(), 1)

    def test_requires_token(self):
        r = self.client.post(reverse("api_teacher_generate", args=[self.book.pk]), data="{}", content_type="application/json")
        self.assertEqual(r.status_code, 401)

    def test_job_visible_on_web(self):
        with mock.patch(START, return_value=True):
            jid = self.gen(self.a).json()["job"]["id"]
        web = Client()
        web.login(username="ali", password=PW)
        self.assertEqual(web.get(reverse("job_detail", args=[jid])).status_code, 200)


class ListDetailStatusTests(JobBase):
    def test_list_scoping(self):
        mine = self.job(self.sana)
        admins = self.job(self.ali)
        theirs = self.job(self.bilal, book=self.other_book)
        ids = lambda token: sorted(j["id"] for j in self.get("api_teacher_jobs", token).json()["jobs"])
        self.assertEqual(ids(self.t), [mine.pk])                    # teacher sirf apni
        self.assertEqual(ids(self.a), sorted([mine.pk, admins.pk]))  # admin school ki sab
        self.assertEqual(ids(self.b), [theirs.pk])                   # doosra school alag

    def test_list_filters(self):
        done = self.job(status=GenerationJob.DONE)
        queued = self.job(status=GenerationJob.QUEUED)
        sub = Subject.objects.create(owner=self.ali, name="S2")
        book2 = Book.objects.create(owner=self.ali, subject=sub, title="B2", file="books/b.pdf", page_count=5)
        other_book_job = self.job(book=book2, status=GenerationJob.DONE)
        ids = lambda **q: sorted(j["id"] for j in self.get("api_teacher_jobs", self.a, **q).json()["jobs"])
        self.assertEqual(ids(active=1), [queued.pk])
        self.assertEqual(ids(status="done"), sorted([done.pk, other_book_job.pk]))
        self.assertEqual(ids(book=book2.pk), [other_book_job.pk])
        self.assertEqual(self.get("api_teacher_jobs", self.a, status="bogus").status_code, 400)
        self.assertEqual(self.get("api_teacher_jobs", self.a, book="x").status_code, 400)

    def test_list_pagination_and_counts(self):
        j = self.job()
        Question.objects.create(owner=self.ali, subject=self.book.subject, text="q", book=self.book, generation=j)
        for _ in range(21):
            self.job()
        p1 = self.get("api_teacher_jobs", self.a).json()
        p2 = self.get("api_teacher_jobs", self.a, page=2).json()
        self.assertEqual((len(p1["jobs"]), len(p2["jobs"]), p1["total"], p1["pages"]), (20, 2, 22, 2))
        made = {x["id"]: x["made"] for x in p1["jobs"] + p2["jobs"]}
        self.assertEqual(made[j.pk], 1)

    def test_stuck_running_job_shows_failed_after_restart(self):
        j = self.job(status=GenerationJob.RUNNING)                  # _RUNNING mein nahi: server restart ho chuka
        d = self.get("api_teacher_jobs", self.a).json()["jobs"][0]
        self.assertEqual(d["status"], "failed")
        self.assertIn("dobara chalne", d["message"])
        self.assertTrue(d["can_start"])
        self.assertEqual(GenerationJob.objects.get(pk=j.pk).status, GenerationJob.FAILED)

    def test_detail(self):
        j = self.job(self.sana, params={"counts": {"MCQ": 4}, "marks": {"MCQ": 2}, "total_questions": 4, "total_marks": 8,
                                        "total_pages": 5, "scope": "selected", "language": "same", "difficulty": "mixed",
                                        "ranges": [{"title": "Chapter 2", "start": 6, "end": 10, "chapter_id": self.c2.pk}]})
        Question.objects.create(owner=self.sana, subject=self.book.subject, text="a", book=self.book, generation=j, approved=True)
        Question.objects.create(owner=self.sana, subject=self.book.subject, text="b", book=self.book, generation=j, approved=False)
        d = self.get("api_teacher_job", self.a, [j.pk]).json()["job"]           # admin dusre ki job dekh sakta hai
        self.assertEqual((d["made"], d["n_pending"], d["owner"], d["can_review"]), (2, 1, "sana", True))
        self.assertEqual(d["params"]["ranges"], [{"title": "Chapter 2", "start": 6, "end": 10}])
        self.assertEqual(d["params"]["total_marks"], 8)
        self.assertNotIn("chapter_id", json.dumps(d["params"]["ranges"]))
        self.assertEqual(self.get("api_teacher_job", self.t, [j.pk]).status_code, 200)   # apni job

    def test_detail_scoping_404(self):
        admins = self.job(self.ali)
        self.assertEqual(self.get("api_teacher_job", self.t, [admins.pk]).status_code, 404)   # teacher doosre ki nahi
        self.assertEqual(self.get("api_teacher_job", self.b, [admins.pk]).status_code, 404)   # doosra school nahi
        self.assertEqual(self.get("api_teacher_job_status", self.t, [admins.pk]).status_code, 404)
        self.assertEqual(self.get("api_teacher_job", self.a, [999999]).status_code, 404)

    def test_status_shape(self):
        j = self.job(status=GenerationJob.QUEUED, done_steps=3, total_steps=6, message="chal raha hai")
        d = self.get("api_teacher_job_status", self.a, [j.pk]).json()
        self.assertEqual((d["status"], d["active"], d["percent"], d["done"], d["total"], d["message"], d["made"]),
                         ("queued", True, 50, 3, 6, "chal raha hai", 0))
        self.assertTrue(d["can_cancel"] and d["can_start"])

    def test_api_key_never_in_responses(self):
        j = self.job(status=GenerationJob.FAILED,
                     message="Gemini error. x-goog-api-key: AIzaSyD1234567890abcdefghijklmn aur sk-ant-abcdefghijkl1234")
        for name in ("api_teacher_job", "api_teacher_job_status"):
            raw = self.get(name, self.a, [j.pk]).content.decode()
            self.assertNotIn("AIzaSyD", raw)
            self.assertNotIn("sk-ant-", raw)
        raw = self.get("api_teacher_jobs", self.a).content.decode()
        self.assertNotIn("AIzaSyD", raw)

    def test_requires_token(self):
        self.assertEqual(self.client.get(reverse("api_teacher_jobs")).status_code, 401)


class StartCancelTests(JobBase):
    def test_retry_failed_job(self):
        j = self.job(status=GenerationJob.FAILED)
        with mock.patch(START, return_value=True) as m:
            r = self.act("api_teacher_job_start", self.a, j.pk)
        self.assertEqual(r.status_code, 200)
        m.assert_called_once_with(j.pk)

    def test_start_refused_when_done_or_running(self):
        j = self.job(status=GenerationJob.DONE)
        with mock.patch(START, return_value=False):
            r = self.act("api_teacher_job_start", self.a, j.pk)
        self.assertEqual(r.status_code, 409)
        self.assertIn("shuru nahi ho sakta", r.json()["error"])

    def test_retry_of_job_stuck_by_restart_works(self):
        j = self.job(status=GenerationJob.RUNNING)                    # restart se atki
        with mock.patch(START, return_value=True) as m:
            r = self.act("api_teacher_job_start", self.a, j.pk)
        self.assertEqual(r.status_code, 200)
        m.assert_called_once_with(j.pk)
        self.assertEqual(GenerationJob.objects.get(pk=j.pk).status, GenerationJob.FAILED)   # pehle failed kiya gaya

    def test_start_does_not_use_daily_quota(self):
        j = self.job(status=GenerationJob.FAILED)
        with override_settings(MAX_JOBS_PER_DAY=1), mock.patch(START, return_value=True):
            self.assertEqual(self.act("api_teacher_job_start", self.a, j.pk).status_code, 200)

    def test_scoping(self):
        admins = self.job(self.ali, status=GenerationJob.FAILED)
        teachers = self.job(self.sana, status=GenerationJob.FAILED)
        with mock.patch(START, return_value=True) as m:
            self.assertEqual(self.act("api_teacher_job_start", self.t, admins.pk).status_code, 404)
            self.assertEqual(self.act("api_teacher_job_start", self.b, admins.pk).status_code, 404)
            self.assertEqual(self.act("api_teacher_job_start", self.a, teachers.pk).status_code, 200)   # admin sab
        self.assertEqual(m.call_count, 1)

    def test_cancel_queued(self):
        j = self.job(status=GenerationJob.QUEUED)
        r = self.act("api_teacher_job_cancel", self.a, j.pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["job"]["status"], "cancelled")
        self.assertIn("cancel", GenerationJob.objects.get(pk=j.pk).message)

    def test_cancel_running_sets_flag(self):
        j = self.job(status=GenerationJob.RUNNING)
        services._RUNNING.add(j.pk)                                   # asli chalti hui job (restart nahi hua)
        self.addCleanup(services._RUNNING.discard, j.pk)
        r = self.act("api_teacher_job_cancel", self.a, j.pk)
        self.assertEqual(r.status_code, 200)
        row = GenerationJob.objects.get(pk=j.pk)
        self.assertTrue(row.cancel_requested)
        self.assertEqual(row.status, GenerationJob.RUNNING)           # thread khud rukegi
        self.assertIn("Cancel ho raha", row.message)

    def test_cancel_finished_gives_409(self):
        for st in (GenerationJob.DONE, GenerationJob.FAILED, GenerationJob.CANCELLED):
            j = self.job(status=st)
            r = self.act("api_teacher_job_cancel", self.a, j.pk)
            self.assertEqual(r.status_code, 409, st)
            self.assertFalse(r.json()["ok"])

    def test_cancel_scoping(self):
        admins = self.job(self.ali, status=GenerationJob.QUEUED)
        teachers = self.job(self.sana, status=GenerationJob.QUEUED)
        self.assertEqual(self.act("api_teacher_job_cancel", self.t, admins.pk).status_code, 404)
        self.assertEqual(self.act("api_teacher_job_cancel", self.b, admins.pk).status_code, 404)
        self.assertEqual(self.act("api_teacher_job_cancel", self.t, teachers.pk).status_code, 200)
        self.assertEqual(GenerationJob.objects.get(pk=admins.pk).status, GenerationJob.QUEUED)

    def test_get_not_allowed(self):
        j = self.job(status=GenerationJob.QUEUED)
        r = self.client.get(reverse("api_teacher_job_cancel", args=[j.pk]), **auth(self.a))
        self.assertEqual(r.status_code, 405)
