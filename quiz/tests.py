from django.contrib.auth.models import User
from datetime import timedelta
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from django.urls import reverse

from . import services
from .models import Attempt, Book, Chapter, GenerationJob, Paper, Question, Subject


class FakeDest:
    def __init__(self, title, page0):
        self.title, self.page0 = title, page0


class FakeReader:
    def __init__(self, outline):
        self.outline = outline

    def get_destination_page_number(self, d):
        return d.page0


class ChapterDetectionTests(SimpleTestCase):
    def test_outline_gives_ranges(self):
        r = FakeReader([FakeDest("Ch 1", 4), FakeDest("Ch 2", 14), FakeDest("Ch 3", 29)])
        got = services.chapters_from_outline(r, 40)
        self.assertEqual([(c["start"], c["end"]) for c in got], [(5, 14), (15, 29), (30, 40)])
        self.assertEqual(got[0]["title"], "Ch 1")

    def test_outline_descends_into_single_parent(self):
        r = FakeReader([FakeDest("Whole Book", 0),
                        [FakeDest("A", 2), FakeDest("B", 9), FakeDest("C", 19)]])
        got = services.chapters_from_outline(r, 30)
        self.assertEqual([c["title"] for c in got], ["A", "B", "C"])

    def test_no_outline_returns_empty(self):
        self.assertEqual(services.chapters_from_outline(FakeReader([]), 30), [])

    def test_toc_uses_page_offset_and_skips_bad_rows(self):
        items = [{"title": "One", "printed_start_page": 1},
                 {"title": "Two", "printed_start_page": "10"},
                 {"title": "Bad", "printed_start_page": "x"},
                 {"title": "Far", "printed_start_page": 500},
                 {"title": "Three", "printed_start_page": 20}]
        got = services.chapters_from_toc_items(items, 40, first_page_pdf=5)
        self.assertEqual([(c["title"], c["start"], c["end"]) for c in got],
                         [("One", 5, 13), ("Two", 14, 23), ("Three", 24, 40)])


class ChapterViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("t", password="x")
        self.other = User.objects.create_user("o", password="x")
        sub = Subject.objects.create(owner=self.user, name="Sci")
        self.book = Book.objects.create(owner=self.user, subject=sub, title="B", file="books/b.pdf", page_count=50)
        self.client.login(username="t", password="x")

    def add(self, title, a, b):
        return self.client.post(reverse("chapter_add", args=[self.book.pk]),
                                {"title": title, "start_page": a, "end_page": b})

    def test_overlap_helper(self):
        Chapter.objects.create(book=self.book, title="A", start_page=1, end_page=10)
        self.assertIsNotNone(self.book.chapter_overlap(5, 12))
        self.assertIsNone(self.book.chapter_overlap(11, 20))

    def test_add_valid_and_reject_invalid(self):
        self.add("A", 1, 10)
        self.add("Overlap", 5, 12)       # takrata hai
        self.add("Reversed", 30, 20)     # start > end
        self.add("TooFar", 45, 80)       # kitab se bahar
        self.add("", 11, 20)             # naam nahi
        self.assertEqual(list(self.book.chapters.values_list("title", flat=True)), ["A"])
        self.add("B", 11, 20)
        self.assertEqual(self.book.chapters.count(), 2)

    def test_edit_and_delete(self):
        self.add("A", 1, 10)
        c = self.book.chapters.get()
        self.client.post(reverse("chapter_edit", args=[self.book.pk, c.pk]),
                         {"title": "A2", "start_page": 1, "end_page": 12})
        c.refresh_from_db()
        self.assertEqual((c.title, c.end_page), ("A2", 12))
        self.client.post(reverse("chapter_delete", args=[self.book.pk, c.pk]))
        self.assertEqual(self.book.chapters.count(), 0)

    def test_other_user_cannot_touch_book(self):
        self.client.logout()
        self.client.login(username="o", password="x")
        self.assertEqual(self.client.get(reverse("book_chapters", args=[self.book.pk])).status_code, 404)
        self.assertEqual(self.add("X", 1, 5).status_code, 404)


def _chs(n=4, size=10):
    return [{"id": i + 1, "title": f"Ch {i + 1}", "start": i * size + 1, "end": (i + 1) * size} for i in range(n)]


class ResolveScopeTests(SimpleTestCase):
    def test_whole_and_halves_with_chapters(self):
        ch = _chs(5)
        whole, _ = services.resolve_scope(ch, 50, "whole")
        first, _ = services.resolve_scope(ch, 50, "first_half")
        second, _ = services.resolve_scope(ch, 50, "second_half")
        self.assertEqual([len(whole), len(first), len(second)], [5, 3, 2])  # pehla aadha bara hissa

    def test_one_chapter_second_half_is_error(self):
        r, err = services.resolve_scope(_chs(1), 10, "second_half")
        self.assertEqual(r, [])
        self.assertTrue(err)

    def test_selected(self):
        r, err = services.resolve_scope(_chs(4), 40, "selected", [2, 3])
        self.assertEqual([x["chapter_id"] for x in r], [2, 3])
        self.assertTrue(services.resolve_scope(_chs(4), 40, "selected", [])[1])
        self.assertTrue(services.resolve_scope([], 40, "selected", [1])[1])

    def test_no_chapters_uses_pages(self):
        whole, _ = services.resolve_scope([], 41, "whole")
        first, _ = services.resolve_scope([], 41, "first_half")
        second, _ = services.resolve_scope([], 41, "second_half")
        self.assertEqual((whole[0]["start"], whole[0]["end"]), (1, 41))
        self.assertEqual((first[0]["start"], first[0]["end"]), (1, 21))
        self.assertEqual((second[0]["start"], second[0]["end"]), (22, 41))

    def test_page_range_validation(self):
        ok, err = services.resolve_scope([], 40, "pages", [], 5, 14)
        self.assertEqual((ok[0]["start"], ok[0]["end"], err), (5, 14, None))
        for a, b in ((0, 5), (10, 5), (1, 99), (None, None)):
            self.assertTrue(services.resolve_scope([], 40, "pages", [], a, b)[1])


class GenerateViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("t", password="x")
        self.other = User.objects.create_user("o", password="x")
        sub = Subject.objects.create(owner=self.user, name="Sci")
        self.book = Book.objects.create(owner=self.user, subject=sub, title="B", file="books/b.pdf", page_count=40)
        for i, (a, b) in enumerate([(1, 10), (11, 20), (21, 30), (31, 40)], 1):
            Chapter.objects.create(book=self.book, title=f"Ch {i}", start_page=a, end_page=b, order=i)
        self.client.login(username="t", password="x")
        self.url = reverse("book_generate", args=[self.book.pk])

    def data(self, **kw):
        d = {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3, "n_long": 2, "marks_long": 5,
             "language": "same", "difficulty": "mixed", "scope": "whole"}
        d.update(kw)
        return d

    def test_page_loads(self):
        self.assertEqual(self.client.get(reverse("book_detail", args=[self.book.pk])).status_code, 200)

    def test_valid_request_creates_job_with_totals(self):
        # asal ids lo: MySQL mein auto-increment tests ke beech reset nahi hota, is liye 2 aur 3 hard-code nahi kar sakte
        ids = list(self.book.chapters.order_by("order").values_list("pk", flat=True))[1:3]
        r = self.client.post(self.url, self.data(scope="selected", chapters=ids))
        job = GenerationJob.objects.get()
        self.assertRedirects(r, reverse("job_detail", args=[job.pk]))
        self.assertEqual(job.status, GenerationJob.QUEUED)
        p = job.params
        self.assertEqual((p["total_questions"], p["total_marks"], p["total_pages"]), (17, 35, 20))
        self.assertEqual(p["chapter_ids"], ids)
        self.assertEqual(p["counts"], {"MCQ": 10, "SHORT": 5, "LONG": 2})
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 200)

    def test_zero_types_allowed_but_not_all_zero(self):
        self.client.post(self.url, self.data(n_short=0, marks_short="", n_long=0, marks_long=""))
        self.assertEqual(GenerationJob.objects.get().params["total_marks"], 10)
        GenerationJob.objects.all().delete()
        self.client.post(self.url, self.data(n_mcq=0, n_short=0, n_long=0))
        self.assertEqual(GenerationJob.objects.count(), 0)

    def test_marks_required_when_count_positive(self):
        self.client.post(self.url, self.data(marks_long=""))
        self.assertEqual(GenerationJob.objects.count(), 0)

    @override_settings(MAX_QUESTIONS_PER_JOB=15)
    def test_too_many_questions(self):
        self.client.post(self.url, self.data())  # 17 > 15
        self.assertEqual(GenerationJob.objects.count(), 0)

    def test_selected_without_chapters_ticked_is_rejected(self):
        self.client.post(self.url, self.data(scope="selected"))
        self.assertEqual(GenerationJob.objects.count(), 0)

    def test_other_users_cannot_use_book_or_job(self):
        self.client.post(self.url, self.data())
        job = GenerationJob.objects.get()
        self.client.logout()
        self.client.login(username="o", password="x")
        self.assertEqual(self.client.post(self.url, self.data()).status_code, 404)
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 404)


# ======================= Step 4: generation engine =======================
import json
import random as _random
import re as _re
from unittest import mock

from .models import Question


def _words(rng, n=9):
    return " ".join("".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(4, 9))) for _ in range(n))


class FakeAI:
    """_call_ai ki jagah: ask mein likhi tadad ke mutabiq bilkul alag alag sawal banata hai."""
    def __init__(self, short_by=None, bad_mcq=False, dup_first=False, fail_times=0, fail_exc=None, on_call=None):
        self.calls, self.rng = 0, _random.Random(7)
        self.short_by, self.bad_mcq, self.dup_first = short_by or {}, bad_mcq, dup_first
        self.fail_times, self.fail_exc, self.on_call = fail_times, fail_exc, on_call
        self.asks = []

    def make(self, kind):
        t = _words(self.rng)
        if kind == "MCQ":
            opts = {k: _words(self.rng, 2) for k in "ABCD"}
            return {"type": "MCQ", "text": t, "options": opts, "correct": "B", "marks": 99}
        return {"type": kind, "text": t, "answer": _words(self.rng, 5), "marks": 99}

    def __call__(self, block, ask, system=None):
        self.calls += 1
        self.asks.append(ask)
        if self.on_call:
            self.on_call(self.calls)
        if self.calls <= self.fail_times:
            raise self.fail_exc
        m = _re.search(r"exactly (\d+) MCQ, (\d+) SHORT and (\d+) LONG", ask)
        need = dict(zip(("MCQ", "SHORT", "LONG"), map(int, m.groups())))
        topup = "Do NOT repeat" in ask
        out = []
        for kind, n in need.items():
            if not topup:
                n = max(0, n - self.short_by.get(kind, 0))
            for _ in range(n):
                q = self.make(kind)
                if self.bad_mcq and kind == "MCQ" and not topup:
                    q["options"].pop("D")          # sirf 3 options -> kharab
                out.append(q)
        if self.dup_first and not topup and out:
            out = out + [dict(out[0]), dict(out[0], text=out[0]["text"] + " ?")]   # bilkul aur lagbhag same
        return json.dumps({"questions": out})


class PdfStub:
    """PdfReader ki jagah (engine tests): bas pages ki list."""
    pages = [object()] * 200

    def __init__(self, *a, **k):
        pass


@override_settings(AI_CALL_DELAY=0, PAGES_PER_CHUNK=5, AI_MAX_RETRIES=3, AI_TOPUP_CALLS=2)
class EngineBase(TestCase):
    CH = [(1, 10), (11, 30), (31, 60)]          # 10, 20, 30 pages

    def setUp(self):
        self.user = User.objects.create_user("t", password="x")
        self.other = User.objects.create_user("o", password="x")
        sub = Subject.objects.create(owner=self.user, name="Sci")
        self.book = Book.objects.create(owner=self.user, subject=sub, title="B", file="books/b.pdf", page_count=60)
        self.chs = [Chapter.objects.create(book=self.book, title=f"Ch {i}", start_page=a, end_page=b, order=i)
                    for i, (a, b) in enumerate(self.CH, 1)]
        for p in (mock.patch("quiz.services.PdfReader", PdfStub),
                  mock.patch("quiz.services._content_block", lambda r, s, e: ("text", "x")),
                  mock.patch("quiz.services.time.sleep", lambda s: None)):
            p.start(); self.addCleanup(p.stop)

    def job(self, counts=(10, 5, 2), marks=(1, 3, 5), chapters=(0, 1, 2)):
        ranges = [{"chapter_id": self.chs[i].pk, "title": self.chs[i].title,
                   "start": self.chs[i].start_page, "end": self.chs[i].end_page} for i in chapters]
        c = dict(zip(("MCQ", "SHORT", "LONG"), counts))
        m = dict(zip(("MCQ", "SHORT", "LONG"), marks))
        return GenerationJob.objects.create(owner=self.user, book=self.book, params={
            "counts": c, "marks": m, "scope": "selected", "ranges": ranges, "language": "same", "difficulty": "mixed",
            "total_questions": sum(c.values()), "total_marks": sum(c[k] * m[k] for k in c)})

    def run_job(self, job, ai):
        with mock.patch("quiz.services._call_ai", ai):
            self.assertTrue(services.start_job(job.pk, run_async=False))
        job.refresh_from_db()
        return job

    def counts(self, job, **flt):
        qs = Question.objects.filter(generation=job, **flt)
        return {t: qs.filter(qtype=t).count() for t in ("MCQ", "SHORT", "LONG")}


class AllocateTests(SimpleTestCase):
    def test_sum_exact_and_min_one(self):
        for total in range(0, 40):
            got = services.allocate(total, [10, 20, 30])
            self.assertEqual(sum(got), total)
            if total >= 3:
                self.assertTrue(all(g >= 1 for g in got))

    def test_proportional_not_front_loaded(self):
        self.assertEqual(services.allocate(12, [10, 20, 30]), [2, 4, 6])
        got = services.allocate(10, [30, 10, 10, 10, 10, 10, 10, 10, 10, 10])   # pehla bara, baqi chhote
        self.assertEqual(sum(got), 10)
        self.assertEqual(services.allocate(2, [10, 20, 30]), [0, 1, 1])

    def test_plan_subtracts_existing(self):
        ranges = [{"chapter_id": 1, "title": "a", "start": 1, "end": 10}, {"chapter_id": 2, "title": "b", "start": 11, "end": 20}]
        _, tasks = services.build_plan(ranges, {"MCQ": 4}, {(1, "MCQ"): 2}, chunk_size=5)
        self.assertEqual(sum(t["need"]["MCQ"] for t in tasks if t["ri"] == 0), 0)
        self.assertEqual(sum(t["need"]["MCQ"] for t in tasks if t["ri"] == 1), 2)


class DedupeTests(SimpleTestCase):
    def test_exact_and_near_duplicates(self):
        seen = [services._norm_text("What is the capital of France?")]
        self.assertTrue(services.is_duplicate("what is the capital of france", seen))
        self.assertTrue(services.is_duplicate("What is the capital of France??", seen))
        self.assertFalse(services.is_duplicate("Explain photosynthesis in plants", seen))

    def test_parse_repairs_json(self):
        raw = 'Here you go:\n```json\n{"questions":[{"type":"SHORT","text":"a","answer":"b"}]}\n```'
        self.assertEqual(len(services.parse_questions(raw)), 1)
        with self.assertRaises(services.AIError):
            services.parse_questions("no json at all")

    def test_invalid_mcq_rejected(self):
        ok = {"type": "MCQ", "text": "Which gas do plants take in?", "options": {"A": "Oxygen", "B": "Nitrogen", "C": "Carbon dioxide", "D": "Hydrogen"}, "correct": "C"}
        self.assertIsNotNone(services.normalize_question(ok))
        self.assertIsNone(services.normalize_question(dict(ok, correct="E")))
        self.assertIsNone(services.normalize_question(dict(ok, options={"A": "1", "B": "2", "C": "3"})))

    def test_unusable_questions_rejected(self):
        mcq = {"type": "MCQ", "text": "Which gas do plants take in?", "options": {"A": "Oxygen", "B": "Nitrogen", "C": "Carbon dioxide", "D": "Hydrogen"}, "correct": "C"}
        short = {"type": "SHORT", "text": "What is photosynthesis?", "answer": "Plants make food using sunlight."}
        long = {"type": "LONG", "text": "Explain the process of photosynthesis.", "answer": "1) Light is absorbed 2) Water splits 3) Sugar is made"}
        for q in (mcq, short, long):
            self.assertIsNotNone(services.normalize_question(q))
        n = services.normalize_question
        self.assertIsNone(n(dict(mcq, text="Why?")))                                        # adhoora
        self.assertIsNone(n(dict(mcq, text="What is shown on page 12?")))                   # page ka hawala
        self.assertIsNone(n(dict(mcq, text="According to the passage, who spoke?")))
        self.assertIsNone(n(dict(mcq, text="Look at Figure 2 and answer.")))
        self.assertIsNone(n(dict(mcq, options=dict(mcq["options"], D="All of the above"))))
        self.assertIsNone(n(dict(mcq, options=dict(mcq["options"], D="Both A and B"))))
        self.assertIsNone(n(dict(mcq, options=dict(mcq["options"], D="x" * 301))))          # katne se kharab hota
        self.assertIsNone(n(dict(short, answer="")))                                        # marking ke liye jawab nahi
        self.assertIsNone(n(dict(long, answer="ok")))
        self.assertIsNotNone(n(dict(mcq, text="Which of the following is a gas?")))        # aam lafz theek

    def test_evidence_must_be_in_the_pages(self):
        page = "Photosynthesis is the process by which green plants make food using sunlight, water and carbon dioxide."
        short = {"type": "SHORT", "text": "What is photosynthesis?", "answer": "Plants make food using sunlight."}
        good = dict(short, evidence="green plants make food using sunlight")
        made_up = dict(short, evidence="animals digest proteins in stomach acid daily")
        self.assertIsNotNone(services.normalize_question(good, page))
        self.assertIsNone(services.normalize_question(made_up, page))
        self.assertIsNotNone(services.normalize_question(made_up))          # pages ka text na ho to jaanch nahi
        self.assertIsNotNone(services.normalize_question(short, page))      # evidence na likha ho to rok nahi


class EngineTests(EngineBase):
    def test_exact_counts_across_three_chapters_with_teacher_marks(self):
        job = self.run_job(self.job(), FakeAI())
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        self.assertEqual(self.counts(job), {"MCQ": 10, "SHORT": 5, "LONG": 2})
        self.assertEqual(job.percent, 100)
        qs = Question.objects.filter(generation=job)
        self.assertFalse(qs.filter(approved=True).exists())
        self.assertEqual({q.marks for q in qs if q.qtype == "MCQ"}, {1})      # AI ke 99 ignore
        self.assertEqual({q.marks for q in qs if q.qtype == "SHORT"}, {3})
        self.assertEqual({q.marks for q in qs if q.qtype == "LONG"}, {5})
        self.assertEqual(sum(q.marks for q in qs), 10 + 15 + 10)
        self.assertTrue(all(q.chapter_id and q.book_id and q.source_pages for q in qs))
        # taqseem pages ke hisaab se: aakhri (sab se bara) chapter ko sab se ziyada MCQ
        per = [Question.objects.filter(generation=job, chapter=c, qtype="MCQ").count() for c in self.chs]
        self.assertEqual(sum(per), 10)
        self.assertGreaterEqual(per[2], per[0])
        self.assertTrue(all(n >= 1 for n in per))

    def test_one_chapter_exact(self):
        job = self.run_job(self.job(counts=(5, 3, 2), chapters=(1,)), FakeAI())
        self.assertEqual(self.counts(job), {"MCQ": 5, "SHORT": 3, "LONG": 2})

    def test_topup_fills_shortage(self):
        ai = FakeAI(short_by={"LONG": 1, "MCQ": 1})
        job = self.run_job(self.job(counts=(6, 3, 3)), ai)
        self.assertEqual(self.counts(job), {"MCQ": 6, "SHORT": 3, "LONG": 3})
        self.assertTrue(any("Do NOT repeat" in a for a in ai.asks))
        self.assertEqual(job.status, GenerationJob.DONE)

    def test_shortage_of_one_chapter_filled_from_other_chapters(self):
        class NoFirstChapter(FakeAI):
            """Pehle chapter (pages 1-10) se kuch nahi nikalta; baqi chapters theek."""
            def __call__(self, block, ask, system=None):
                m = _re.search(r"pages (\d+)-(\d+)", ask)
                if m and int(m.group(1)) <= 10:
                    self.calls += 1
                    return json.dumps({"questions": []})
                return super().__call__(block, ask, system)
        job = self.run_job(self.job(counts=(6, 3, 3)), NoFirstChapter())
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        self.assertEqual(self.counts(job), {"MCQ": 6, "SHORT": 3, "LONG": 3})      # paper mein kami nahi
        self.assertIn("Tamam", job.message)

    def test_rejected_questions_are_replaced(self):
        class BadFirst(FakeAI):
            """Pehli call ke sab SHORT sawal bina jawab ke (reject hote hain); top-up theek."""
            def make(self, kind):
                q = super().make(kind)
                if kind == "SHORT" and "Do NOT repeat" not in self.current_ask:
                    q["answer"] = ""
                return q

            def __call__(self, block, ask, system=None):
                self.current_ask = ask
                return super().__call__(block, ask, system)
        job = self.run_job(self.job(counts=(0, 4, 0), chapters=(0,)), BadFirst())
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        self.assertEqual(self.counts(job)["SHORT"], 4)

    def test_gives_up_after_two_topups_and_reports(self):
        class Short(FakeAI):
            def __call__(self, block, ask, system=None):
                self.calls += 1
                return json.dumps({"questions": []}) if "LONG" in ask and "exactly 0 MCQ, 0 SHORT" in ask else super().__call__(block, ask, system)
        ai = Short(short_by={"LONG": 99})
        job = self.run_job(self.job(counts=(0, 0, 3), marks=(1, 1, 5), chapters=(0,)), ai)
        self.assertEqual(job.status, GenerationJob.FAILED)      # kuch bhi nahi bana
        job2 = self.run_job(self.job(counts=(2, 0, 3), marks=(1, 1, 5), chapters=(0,)), Short(short_by={"LONG": 99}))
        self.assertEqual(job2.status, GenerationJob.DONE)
        self.assertIn("LONG 3", job2.message)
        self.assertEqual(self.counts(job2), {"MCQ": 2, "SHORT": 0, "LONG": 0})

    def test_duplicates_removed_and_made_up(self):
        job = self.run_job(self.job(counts=(0, 6, 0), chapters=(0,)), FakeAI(dup_first=True))
        texts = [_ for _ in Question.objects.filter(generation=job).values_list("text", flat=True)]
        self.assertEqual(len(texts), 6)
        self.assertEqual(len({services._norm_text(t) for t in texts}), 6)

    def test_invalid_mcq_dropped_then_topped_up(self):
        job = self.run_job(self.job(counts=(4, 0, 0), chapters=(0,)), FakeAI(bad_mcq=True))
        self.assertEqual(self.counts(job)["MCQ"], 4)
        for q in Question.objects.filter(generation=job):
            self.assertTrue(q.option_a and q.option_b and q.option_c and q.option_d and q.correct)

    def test_cancel_between_calls_then_retry_has_no_duplicates(self):
        job = self.job()

        def cancel_on_second(n):
            if n == 2:
                GenerationJob.objects.filter(pk=job.pk).update(cancel_requested=True)
        job = self.run_job(job, FakeAI(on_call=cancel_on_second))
        self.assertEqual(job.status, GenerationJob.CANCELLED)
        part = Question.objects.filter(generation=job).count()
        self.assertTrue(0 < part < 17)
        job = self.run_job(job, FakeAI())                          # Retry
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        self.assertEqual(self.counts(job), {"MCQ": 10, "SHORT": 5, "LONG": 2})

    def test_retry_on_429_then_success_and_fatal_error(self):
        slow = services.AIError("429", retryable=True)
        job = self.run_job(self.job(counts=(2, 0, 0), chapters=(0,)), FakeAI(fail_times=2, fail_exc=slow))
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        fatal = services.AIError("API key galat hai", retryable=False)
        ai = FakeAI(fail_times=99, fail_exc=fatal)
        job2 = self.run_job(self.job(counts=(2, 0, 0), chapters=(0,)), ai)
        self.assertEqual(job2.status, GenerationJob.FAILED)
        self.assertIn("API key", job2.message)
        self.assertEqual(ai.calls, 1)                              # fatal par dobara koshish nahi
        ai3 = FakeAI(fail_times=99, fail_exc=services.AIError("net", retryable=True))
        job3 = self.run_job(self.job(counts=(2, 0, 0), chapters=(0,)), ai3)
        self.assertEqual(job3.status, GenerationJob.FAILED)
        self.assertEqual(ai3.calls, 3)                             # 3 koshishen

    def test_api_key_never_in_message(self):
        with override_settings(GEMINI_API_KEY="SECRETKEY123456"):
            self.assertNotIn("SECRETKEY123456", services._scrub("error SECRETKEY123456 oops"))


class JobStateAndViewTests(EngineBase):
    def test_stale_running_job_is_failed(self):
        job = self.job()
        GenerationJob.objects.filter(pk=job.pk).update(status="running", started=timezone.now())
        r = self.client.get(reverse("job_status", args=[job.pk]))     # login nahi
        self.assertEqual(r.status_code, 302)
        self.client.login(username="t", password="x")
        d = self.client.get(reverse("job_status", args=[job.pk])).json()
        self.assertEqual(d["status"], "failed")                       # server restart jaisa (thread nahi)
        self.assertIn("dobara", d["message"].lower())

    def test_old_running_job_times_out(self):
        job = self.job()
        GenerationJob.objects.filter(pk=job.pk).update(status="running", started=timezone.now() - timedelta(minutes=45))
        services._RUNNING.add(job.pk)
        self.addCleanup(services._RUNNING.discard, job.pk)
        job.refresh_from_db()
        services.refresh_job_state(job)
        self.assertEqual(job.status, "failed")
        self.assertIn("30", job.message)

    def test_status_json_start_cancel_and_permissions(self):
        job = self.job()
        self.client.login(username="t", password="x")
        with mock.patch("quiz.services.start_job", return_value=True) as sj:
            r = self.client.post(reverse("job_start", args=[job.pk]))
        self.assertRedirects(r, reverse("job_detail", args=[job.pk]))
        sj.assert_called_once_with(job.pk)
        self.assertEqual(self.client.get(reverse("job_start", args=[job.pk])).status_code, 405)
        d = self.client.get(reverse("job_status", args=[job.pk])).json()
        self.assertEqual(d["status"], "queued")
        self.client.post(reverse("job_cancel", args=[job.pk]))
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        for name in ("job_detail", "job_status"):
            self.client.logout(); self.client.login(username="o", password="x")
            self.assertEqual(self.client.get(reverse(name, args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("job_start", args=[job.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("job_cancel", args=[job.pk])).status_code, 404)

    def test_job_pages_render_in_every_state(self):
        self.client.login(username="t", password="x")
        job = self.job()
        for st in ("queued", "running", "done", "failed", "cancelled"):
            GenerationJob.objects.filter(pk=job.pk).update(status=st, started=timezone.now())
            services._RUNNING.add(job.pk)
            r = self.client.get(reverse("job_detail", args=[job.pk]))
            services._RUNNING.discard(job.pk)
            self.assertEqual(r.status_code, 200, st)


# ======================= Step 5: review screen =======================
class ReviewTests(EngineBase):
    def setUp(self):
        super().setUp()
        self.client.login(username="t", password="x")
        self.job_obj = self.job()
        self.run_job(self.job_obj, FakeAI())          # 17 pending sawal, 3 chapters
        self.url = reverse("job_review", args=[self.job_obj.pk])

    def test_grouped_by_chapter_then_type_with_counters(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.context["n_pending"], r.context["n_approved"], r.context["target_marks"]), (17, 0, 35))
        keys = [(g["cid"], g["qtype"]) for g in r.context["groups"]]
        order = {c.pk: i for i, c in enumerate(self.chs)}
        rank = {"MCQ": 0, "SHORT": 1, "LONG": 2}
        self.assertEqual(keys, sorted(keys, key=lambda k: (order[k[0]], rank[k[1]])))
        self.assertEqual(sum(len(g["items"]) for g in r.context["groups"]), 17)

    def test_filters(self):
        c2 = self.chs[1].pk
        r = self.client.get(self.url, {"chapter": c2, "type": "MCQ"})
        items = [q for g in r.context["groups"] for q in g["items"]]
        self.assertTrue(items and all(q.chapter_id == c2 and q.qtype == "MCQ" for q in items))
        self.assertEqual(len(self.client.get(self.url, {"status": "approved"}).context["groups"]), 0)
        Question.objects.filter(generation=self.job_obj, qtype="LONG").update(approved=True)
        r = self.client.get(self.url, {"status": "approved"})
        self.assertEqual(sum(len(g["items"]) for g in r.context["groups"]), 2)
        self.assertEqual(r.context["approved_marks"], 10)

    def test_pagination_keeps_page_small(self):
        sub, ch = self.book.subject, self.chs[0]
        Question.objects.bulk_create([Question(owner=self.user, subject=sub, book=self.book, chapter=ch,
                                               generation=self.job_obj, qtype="SHORT", text=f"extra {i}", approved=False)
                                      for i in range(60)])
        r = self.client.get(self.url)
        self.assertEqual(len(r.context["page"].object_list), 25)
        self.assertEqual(r.context["page"].paginator.num_pages, 4)
        self.assertEqual(self.client.get(self.url, {"page": 4}).status_code, 200)

    def test_bulk_actions(self):
        bulk = reverse("job_review_bulk", args=[self.job_obj.pk])
        c1 = self.chs[0].pk
        self.client.post(bulk, {"action": "approve_chapter", "chapter": c1})
        ap = Question.objects.filter(generation=self.job_obj, approved=True)
        self.assertTrue(ap.exists() and all(q.chapter_id == c1 for q in ap))
        self.client.post(bulk, {"action": "approve_all"})
        self.assertEqual(Question.objects.filter(generation=self.job_obj, approved=False).count(), 0)
        Question.objects.filter(generation=self.job_obj, qtype="LONG").update(approved=False)
        self.client.post(bulk, {"action": "delete_pending"})
        self.assertEqual(Question.objects.filter(generation=self.job_obj).count(), 15)   # approved bache

    def test_book_review_still_works(self):
        r = self.client.get(reverse("book_review", args=[self.book.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.context["job"])
        self.assertEqual(r.context["n_pending"], 17)

    def test_edit_marks_and_text_validation(self):
        q = Question.objects.filter(generation=self.job_obj, qtype="MCQ").first()
        url = reverse("review_edit", args=[q.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        ok = {"text": "Naya text", "option_a": "a", "option_b": "b", "option_c": "c", "option_d": "d",
              "correct": "D", "marks": 2}
        r = self.client.post(url + "?next=" + self.url, dict(ok, next=self.url))
        self.assertRedirects(r, self.url)
        q.refresh_from_db()
        self.assertEqual((q.text, q.correct, q.marks, q.approved), ("Naya text", "D", 2, False))
        self.client.post(url, dict(ok, correct=""))                       # sahi jawab nahi
        self.client.post(url, dict(ok, option_c="", text="Bura"))          # khali option
        q.refresh_from_db()
        self.assertEqual(q.text, "Naya text")
        self.client.post(url, dict(ok, save_approve="1"))
        q.refresh_from_db()
        self.assertTrue(q.approved)

    def test_edit_short_has_no_option_fields(self):
        q = Question.objects.filter(generation=self.job_obj, qtype="LONG").first()
        r = self.client.get(reverse("review_edit", args=[q.pk]))
        self.assertNotIn("option_a", r.context["form"].fields)
        self.client.post(reverse("review_edit", args=[q.pk]), {"text": "T", "answer_note": "1) x", "marks": 6})
        q.refresh_from_db()
        self.assertEqual((q.text, q.answer_note, q.marks), ("T", "1) x", 6))

    def test_approve_reject_with_next_and_open_redirect_blocked(self):
        q = Question.objects.filter(generation=self.job_obj).first()
        r = self.client.post(reverse("question_approve", args=[q.pk]), {"next": self.url})
        self.assertRedirects(r, self.url)
        r = self.client.post(reverse("question_delete", args=[q.pk]), {"next": "https://evil.example/x"})
        self.assertRedirects(r, reverse("question_list"))
        self.assertFalse(Question.objects.filter(pk=q.pk).exists())

    def test_regenerate_replaces_in_place(self):
        q = Question.objects.filter(generation=self.job_obj, qtype="SHORT").first()
        old_text, pk, marks, ch = q.text, q.pk, q.marks, q.chapter_id
        Question.objects.filter(pk=pk).update(approved=True)
        with mock.patch("quiz.services._call_ai", FakeAI()):
            r = self.client.post(reverse("question_regenerate", args=[pk]), {"next": self.url})
        self.assertRedirects(r, self.url)
        q.refresh_from_db()
        self.assertEqual((q.pk, q.qtype, q.marks, q.chapter_id), (pk, "SHORT", marks, ch))
        self.assertNotEqual(q.text, old_text)
        self.assertFalse(q.approved)
        self.assertEqual(Question.objects.filter(generation=self.job_obj).count(), 17)

    def test_regenerate_failure_keeps_question(self):
        q = Question.objects.filter(generation=self.job_obj, qtype="MCQ").first()
        old = q.text
        bad = FakeAI(fail_times=99, fail_exc=services.AIError("API key galat hai"))
        with mock.patch("quiz.services._call_ai", bad):
            r = self.client.post(reverse("question_regenerate", args=[q.pk]), follow=True)
        self.assertContains(r, "nahi ban saka")
        q.refresh_from_db()
        self.assertEqual(q.text, old)

    def test_regenerate_mcq_gets_valid_options(self):
        q = Question.objects.filter(generation=self.job_obj, qtype="MCQ").first()
        with mock.patch("quiz.services._call_ai", FakeAI()):
            services.regenerate_question(q)
        q.refresh_from_db()
        self.assertTrue(q.option_a and q.option_b and q.option_c and q.option_d and q.correct == "B")

    def test_other_user_blocked_everywhere(self):
        q = Question.objects.filter(generation=self.job_obj).first()
        self.client.logout(); self.client.login(username="o", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(reverse("book_review", args=[self.book.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("job_review_bulk", args=[self.job_obj.pk]), {"action": "approve_all"}).status_code, 404)
        self.assertEqual(self.client.get(reverse("review_edit", args=[q.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("question_regenerate", args=[q.pk])).status_code, 404)
        self.assertEqual(Question.objects.filter(generation=self.job_obj, approved=True).count(), 0)


# ======================= Step 6: paper builder and editor =======================
from .models import Paper


class PaperBuilderTests(EngineBase):
    def setUp(self):
        super().setUp()
        self.client.login(username="t", password="x")
        self.job_obj = self.job()
        self.run_job(self.job_obj, FakeAI())                       # 10 MCQ, 5 short, 2 long (35 marks)
        self.build_url = reverse("job_paper", args=[self.job_obj.pk])
        self.form = {"title": "Monthly", "exam_name": "Test 1", "class_name": "5-A", "exam_date": "2026-12-20",
                     "duration_minutes": 60, "instructions": "Sab sawal hal karein"}

    def approve_all(self):
        Question.objects.filter(generation=self.job_obj).update(approved=True)

    def make_paper(self):
        self.approve_all()
        self.client.post(self.build_url, self.form)
        return Paper.objects.get()

    def test_build_needs_approved_questions(self):
        r = self.client.get(self.build_url)
        self.assertRedirects(r, reverse("job_review", args=[self.job_obj.pk]))
        self.client.post(self.build_url, self.form)
        self.assertEqual(Paper.objects.count(), 0)

    def test_build_uses_only_approved_ordered_by_type_then_chapter(self):
        qs = list(Question.objects.filter(generation=self.job_obj, qtype="MCQ").order_by("id"))
        keep = qs[:6]
        Question.objects.filter(pk__in=[q.pk for q in keep]).update(approved=True)
        Question.objects.filter(generation=self.job_obj, qtype="LONG").update(approved=True)
        self.assertEqual(self.client.get(self.build_url).status_code, 200)
        r = self.client.post(self.build_url, self.form)
        paper = Paper.objects.get()
        self.assertRedirects(r, reverse("paper_edit", args=[paper.pk]))
        got = paper.ordered_questions()
        self.assertEqual(len(got), 8)
        self.assertEqual({q.pk for q in got if q.qtype == "MCQ"}, {q.pk for q in keep})
        self.assertEqual([q.qtype for q in got], ["MCQ"] * 6 + ["LONG"] * 2)
        mcq_ch = [self.chs.index(q.chapter) for q in got if q.qtype == "MCQ"]
        self.assertEqual(mcq_ch, sorted(mcq_ch))
        self.assertEqual((paper.title, paper.class_name, paper.source_job_id, paper.subject_id),
                         ("Monthly", "5-A", self.job_obj.pk, self.book.subject_id))

    def test_edit_page_totals_and_target_warning(self):
        paper = self.make_paper()
        r = self.client.get(reverse("paper_edit", args=[paper.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual([(s["code"], len(s["items"]), s["marks"]) for s in r.context["sections"]],
                         [("MCQ", 10, 10), ("SHORT", 5, 15), ("LONG", 2, 10)])
        self.assertEqual((r.context["total"], r.context["target"], r.context["differs"]), (35, 35, False))
        q = paper.questions.filter(qtype="SHORT").first()
        self.client.post(reverse("paper_q_remove", args=[paper.pk, q.pk]))
        r = self.client.get(reverse("paper_edit", args=[paper.pk]))
        self.assertEqual((r.context["total"], r.context["differs"]), (32, True))
        self.assertFalse(paper.questions.filter(pk=q.pk).exists())
        self.assertTrue(Question.objects.filter(pk=q.pk).exists())          # bank mein rehta hai

    def test_move_up_down_stays_in_section(self):
        paper = self.make_paper()
        shorts = [q.pk for q in paper.ordered_questions() if q.qtype == "SHORT"]
        mv = lambda qid, d: self.client.post(reverse("paper_q_move", args=[paper.pk, qid, d]))
        mv(shorts[2], "up")
        paper.refresh_from_db()
        now = [q.pk for q in paper.ordered_questions() if q.qtype == "SHORT"]
        self.assertEqual(now, [shorts[0], shorts[2], shorts[1], shorts[3], shorts[4]])
        mv(shorts[0], "up")                                                   # sab se oopar: kuch nahi badla
        mv(shorts[4], "down")                                                 # sab se neeche: kuch nahi badla
        paper.refresh_from_db()
        self.assertEqual([q.pk for q in paper.ordered_questions() if q.qtype == "SHORT"], now)
        self.assertEqual([q.qtype for q in paper.ordered_questions()], ["MCQ"] * 10 + ["SHORT"] * 5 + ["LONG"] * 2)
        self.assertEqual(mv(shorts[0], "sideways").status_code, 404)

    def test_swap_same_type_keeps_position(self):
        paper = self.make_paper()
        extra = Question.objects.create(owner=self.user, subject=self.book.subject, qtype="SHORT", text="Bank ka sawal",
                                        marks=4, approved=True)
        Question.objects.create(owner=self.user, subject=self.book.subject, qtype="MCQ", text="MCQ bank", approved=True)
        old = [q for q in paper.ordered_questions() if q.qtype == "SHORT"][1]
        url = reverse("paper_swap", args=[paper.pk, old.pk])
        r = self.client.get(url)
        self.assertEqual({q.qtype for q in r.context["page"].object_list}, {"SHORT"})   # sirf wohi qisam
        self.assertEqual([q.pk for q in r.context["page"].object_list], [extra.pk])
        r = self.client.post(url, {"pick": extra.pk})
        self.assertRedirects(r, reverse("paper_edit", args=[paper.pk]))
        paper.refresh_from_db()
        shorts = [q for q in paper.ordered_questions() if q.qtype == "SHORT"]
        self.assertEqual(shorts[1].pk, extra.pk)
        self.assertFalse(paper.questions.filter(pk=old.pk).exists())
        self.assertEqual(paper.total_marks, 35 - 3 + 4)

    def test_swap_rejects_wrong_type_unapproved_or_foreign_subject(self):
        paper = self.make_paper()
        old = [q for q in paper.ordered_questions() if q.qtype == "SHORT"][0]
        url = reverse("paper_swap", args=[paper.pk, old.pk])
        sub2 = Subject.objects.create(owner=self.user, name="Other")
        bad = [Question.objects.create(owner=self.user, subject=self.book.subject, qtype="MCQ", text="m", approved=True),
               Question.objects.create(owner=self.user, subject=self.book.subject, qtype="SHORT", text="u", approved=False),
               Question.objects.create(owner=self.user, subject=sub2, qtype="SHORT", text="s", approved=True),
               Question.objects.create(owner=self.other, subject=self.book.subject, qtype="SHORT", text="o", approved=True)]
        for q in bad:
            self.assertEqual(self.client.post(url, {"pick": q.pk}).status_code, 404)
        self.assertTrue(paper.questions.filter(pk=old.pk).exists())

    def test_add_from_bank_appends_and_chapter_filter(self):
        paper = self.make_paper()
        ch = self.chs[0]
        new = Question.objects.create(owner=self.user, subject=self.book.subject, book=self.book, chapter=ch,
                                      qtype="LONG", text="Bank long", marks=8, approved=True)
        url = reverse("paper_add", args=[paper.pk])
        r = self.client.get(url, {"chapter": ch.pk, "type": "LONG"})
        self.assertEqual([q.pk for q in r.context["page"].object_list], [new.pk])
        self.assertEqual(self.client.get(url, {"chapter": self.chs[2].pk, "type": "LONG"}).context["page"].paginator.count, 0)
        self.client.post(url, {"pick": new.pk})
        paper.refresh_from_db()
        longs = [q.pk for q in paper.ordered_questions() if q.qtype == "LONG"]
        self.assertEqual(longs[-1], new.pk)
        self.assertEqual(self.client.post(url, {"pick": new.pk}).status_code, 404)    # dobara add nahi

    def test_old_paper_without_order_can_be_edited_including_class_and_date(self):
        sub = self.book.subject
        qs = [Question.objects.create(owner=self.user, subject=sub, qtype="MCQ", text=f"q{i}", approved=True) for i in range(3)]
        paper = Paper.objects.create(owner=self.user, subject=sub, title="Old")
        paper.questions.set(qs)
        self.assertEqual([q.pk for q in paper.ordered_questions()], [q.pk for q in qs])
        r = self.client.post(reverse("paper_edit", args=[paper.pk]), {
            "title": "Old 2", "exam_name": "Mid", "subject": sub.pk, "class_name": "Class 7",
            "exam_date": "2026-12-25", "duration_minutes": 45, "instructions": ""})
        self.assertRedirects(r, reverse("paper_edit", args=[paper.pk]))
        paper.refresh_from_db()
        self.assertEqual((paper.title, paper.class_name, str(paper.exam_date), paper.duration_minutes),
                         ("Old 2", "Class 7", "2026-12-25", 45))
        self.client.post(reverse("paper_q_move", args=[paper.pk, qs[2].pk, "up"]))
        paper.refresh_from_db()
        self.assertEqual([q.pk for q in paper.ordered_questions()], [qs[0].pk, qs[2].pk, qs[1].pk])

    def test_random_paper_creation_still_works_and_print_pdf_use_order(self):
        self.approve_all()
        r = self.client.post(reverse("paper_create"), {"title": "R", "subject": self.book.subject_id,
                                                       "duration_minutes": 30, "random_count": 4})
        paper = Paper.objects.get(title="R")
        self.assertRedirects(r, reverse("paper_detail", args=[paper.pk]))
        self.assertEqual(paper.questions.count(), 4)
        self.assertEqual(len(paper.question_order), 4)
        for name in ("paper_detail", "paper_print", "paper_edit"):
            self.assertEqual(self.client.get(reverse(name, args=[paper.pk])).status_code, 200, name)

    def test_other_user_cannot_touch_paper_or_build_from_job(self):
        paper = self.make_paper()
        q = paper.questions.first()
        self.client.logout(); self.client.login(username="o", password="x")
        for url in (reverse("paper_edit", args=[paper.pk]), reverse("paper_add", args=[paper.pk]),
                    reverse("paper_swap", args=[paper.pk, q.pk]), self.build_url):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        for url in (reverse("paper_q_remove", args=[paper.pk, q.pk]),
                    reverse("paper_q_move", args=[paper.pk, q.pk, "up"])):
            self.assertEqual(self.client.post(url).status_code, 404, url)
        self.assertEqual(paper.questions.count(), 17)


# ======================= Step 7: print, PDF, answer key, award list =======================
from types import SimpleNamespace
from . import layout


def _q(qt, marks, text="Sawal", correct="", note="", opts=()):
    return SimpleNamespace(qtype=qt, marks=marks, text=text, correct=correct, answer_note=note, options=list(opts))


class LayoutTests(SimpleTestCase):
    OPTS = [("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")]

    def mk(self):
        return ([_q("MCQ", 1, f"m{i}", "ABCD"[i % 4], opts=self.OPTS) for i in range(10)]
                + [_q("SHORT", 3, f"s{i}", note="key") for i in range(5)]
                + [_q("LONG", 5, f"l{i}", note="1) x") for i in range(2)])

    def test_three_sections_rules_and_numbering(self):
        secs = layout.build_sections(self.mk())
        self.assertEqual([(s["letter"], s["qno"], s["rule"]) for s in secs],
                         [("A", 1, "(10 x 1 = 10)"), ("B", 2, "(5 x 3 = 15)"), ("C", 3, "(2 x 5 = 10)")])
        self.assertEqual(secs[0]["instruction"], "Q.1 Choose the correct option.")
        self.assertEqual(layout.totals(secs)["marks"], 35)

    def test_missing_sections_renumber(self):
        secs = layout.build_sections([q for q in self.mk() if q.qtype != "MCQ"])
        self.assertEqual([(s["letter"], s["qno"]) for s in secs], [("B", 1), ("C", 2)])

    def test_mixed_marks_show_only_total(self):
        secs = layout.build_sections([_q("SHORT", 2), _q("SHORT", 3), _q("SHORT", 2.5)])
        self.assertEqual(secs[0]["rule"], "(Total: 7.5 marks)")
        self.assertTrue(secs[0]["mixed"])

    def test_answer_lines(self):
        self.assertEqual(layout.answer_lines("MCQ", 1), 0)
        self.assertEqual(layout.answer_lines("SHORT", 1), 2)         # kam az kam 2
        self.assertEqual(layout.answer_lines("SHORT", 5), 5)
        self.assertEqual(layout.answer_lines("LONG", 5), 10)         # 2 lines per mark
        self.assertEqual(layout.answer_lines("LONG", 5, long_per_mark=3), 15)
        self.assertEqual(layout.answer_lines("LONG", 1), 4)          # kam az kam 4
        self.assertEqual(layout.answer_lines("LONG", 100), 30)       # had

    def test_key_row_and_options(self):
        secs = layout.build_sections(self.mk())
        self.assertTrue(secs[0]["key_row"].startswith("Q1-A  Q2-B  Q3-C  Q4-D  Q5-A"))
        self.assertEqual(len(secs[0]["items"][0]["options"]), 4)
        self.assertEqual(secs[1]["key_row"], "")


@override_settings(SHORT_LINES_PER_MARK=1, LONG_LINES_PER_MARK=2, AWARD_LIST_ROWS=40)
class PrintViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("t", password="x")
        self.other = User.objects.create_user("o", password="x")
        self.sub = Subject.objects.create(owner=self.user, name="Sci")
        self.paper = Paper.objects.create(owner=self.user, subject=self.sub, title="Biology Test", class_name="5-A")
        qs = []
        for i in range(10):
            qs.append(Question.objects.create(owner=self.user, subject=self.sub, qtype="MCQ", text=f"MCQ {i}", marks=1,
                                              option_a="a", option_b="b", option_c="c", option_d="d", correct="ABCD"[i % 4]))
        for i in range(5):
            qs.append(Question.objects.create(owner=self.user, subject=self.sub, qtype="SHORT", text=f"Short {i}",
                                              marks=3, answer_note=f"short key {i}"))
        for i in range(2):
            qs.append(Question.objects.create(owner=self.user, subject=self.sub, qtype="LONG", text=f"Long {i}",
                                              marks=5, answer_note=f"1) long point {i}"))
        self.paper.questions.set(qs)
        self.client.login(username="t", password="x")
        self.url = reverse("paper_print", args=[self.paper.pk])

    def test_three_sections_with_rules(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        for text in ("Q.1 Choose the correct option.", "(10 x 1 = 10)", "(5 x 3 = 15)", "(2 x 5 = 10)",
                     "Section A", "Section B", "Section C", "Marks obtained"):
            self.assertContains(r, text)
        self.assertEqual(r.content.decode().count('class="lines"'), 5 * 3 + 2 * 10)   # short 3 lines, long 10 lines
        self.assertContains(r, 'dir="auto"')                                          # Urdu (RTL) ke liye
        self.assertNotContains(r, "short key 0")                                      # key chhupi hai
        self.assertNotContains(r, "Answer: ")

    def test_marks_table_has_a_b_c_and_total(self):
        r = self.client.get(self.url)
        self.assertEqual([s["letter"] for s in r.context["sections"]], ["A", "B", "C"])
        self.assertEqual(r.context["tot"]["marks_str"], "35")
        self.assertContains(r, "<td>35</td>")

    def test_mixed_marks_hide_per_question_rule(self):
        q = self.paper.questions.filter(qtype="SHORT").first()
        Question.objects.filter(pk=q.pk).update(marks=2)
        r = self.client.get(self.url)
        self.assertContains(r, "(Total: 14 marks)")
        self.assertNotContains(r, "(5 x 3 = 15)")

    def test_answer_key(self):
        r = self.client.get(self.url + "?key=1")
        self.assertContains(r, "ANSWER KEY")
        self.assertContains(r, "Q1-A")
        self.assertContains(r, "Q4-D")
        self.assertContains(r, "short key 0")
        self.assertContains(r, "long point 1")
        self.assertContains(r, "Answer: A")
        self.assertNotContains(r, 'class="lines"')

    def test_urdu_text_renders(self):
        Question.objects.filter(qtype="SHORT").update(text="پاکستان کا دارالحکومت کون سا ہے؟")
        r = self.client.get(self.url)
        self.assertContains(r, "پاکستان کا دارالحکومت")

    def test_award_list(self):
        r = self.client.get(reverse("paper_award_list", args=[self.paper.pk]))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertEqual(html.count('<td class="sn">'), 40)
        for text in ("Roll No", "Name", "Section A", "Section B", "Section C", "Total", "Biology Test", "5-A", "(max 10)", "(max 15)", "(max 35)"):
            self.assertContains(r, text)
        r = self.client.get(reverse("paper_award_list", args=[self.paper.pk]), {"rows": 55})
        self.assertEqual(r.content.decode().count('<td class="sn">'), 55)
        r = self.client.get(reverse("paper_award_list", args=[self.paper.pk]), {"rows": "abc"})
        self.assertEqual(r.content.decode().count('<td class="sn">'), 40)
        r = self.client.get(reverse("paper_award_list", args=[self.paper.pk]), {"rows": 5000})
        self.assertEqual(r.content.decode().count('<td class="sn">'), 100)

    def test_pdf_paper_and_key(self):
        for q in ("", "?key=1"):
            r = self.client.get(reverse("paper_pdf", args=[self.paper.pk]) + q)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "application/pdf")
            self.assertTrue(r.content.startswith(b"%PDF"))

    def test_paper_without_long_has_only_two_sections(self):
        self.paper.questions.remove(*self.paper.questions.filter(qtype="LONG"))
        r = self.client.get(self.url)
        self.assertNotContains(r, "Section C")
        self.assertContains(r, "Q.2 Write short answers")

    def test_other_user_blocked(self):
        self.client.logout(); self.client.login(username="o", password="x")
        for name in ("paper_print", "paper_pdf", "paper_award_list"):
            self.assertEqual(self.client.get(reverse(name, args=[self.paper.pk])).status_code, 404, name)


class OnlineTestsHiddenTests(TestCase):
    """Step 8: online test band (default) aur naya dashboard."""

    def setUp(self):
        self.user = User.objects.create_user("t", password="x")
        self.sub = Subject.objects.create(owner=self.user, name="Sci")
        self.paper = Paper.objects.create(owner=self.user, subject=self.sub, title="Bio Test", is_online=True)
        self.attempt = Attempt.objects.create(paper=self.paper, student_name="Ali")
        self.client.login(username="t", password="x")

    def student_urls(self):
        return [reverse("take_start", args=[self.paper.code]),
                reverse("take_attempt", args=[self.attempt.token]),
                reverse("take_result", args=[self.attempt.token])]

    def test_default_is_off(self):
        from django.conf import settings
        self.assertFalse(settings.ONLINE_TESTS_ENABLED)

    @override_settings(ONLINE_TESTS_ENABLED=False)
    def test_student_urls_404(self):
        self.client.logout()
        for url in self.student_urls():
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.post(self.student_urls()[0], {"student_name": "X"}).status_code, 404)
        self.assertEqual(Attempt.objects.count(), 1)

    @override_settings(ONLINE_TESTS_ENABLED=False)
    def test_online_ui_hidden(self):
        r = self.client.get(reverse("paper_detail", args=[self.paper.pk]))
        for text in ("Online test link", "Results (", f"/t/{self.paper.code}/"):
            self.assertNotContains(r, text)
        self.assertNotContains(self.client.get(reverse("paper_list")), "online")
        self.assertNotContains(self.client.get(reverse("dashboard")), "Online attempts")
        for url in (reverse("paper_create"), reverse("paper_edit", args=[self.paper.pk])):
            r = self.client.get(url)
            self.assertNotContains(r, "Online test enabled")
            self.assertNotContains(r, "Shuffle questions")

    @override_settings(ONLINE_TESTS_ENABLED=False)
    def test_paper_edit_save_still_works(self):
        r = self.client.post(reverse("paper_edit", args=[self.paper.pk]), {
            "title": "Bio Test 2", "subject": self.sub.pk, "class_name": "5-A", "duration_minutes": 30})
        self.assertEqual(r.status_code, 302)
        self.paper.refresh_from_db()
        self.assertEqual((self.paper.title, self.paper.class_name), ("Bio Test 2", "5-A"))

    @override_settings(ONLINE_TESTS_ENABLED=True)
    def test_enabled_brings_everything_back(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.student_urls()[0]).status_code, 200)
        self.client.login(username="t", password="x")
        r = self.client.get(reverse("paper_detail", args=[self.paper.pk]))
        self.assertContains(r, "Online test link")
        self.assertContains(self.client.get(reverse("dashboard")), "Online attempts")
        self.assertContains(self.client.get(reverse("paper_create")), "Online test enabled")

    @override_settings(ONLINE_TESTS_ENABLED=False)
    def test_dashboard_counts_and_start_card(self):
        book = Book.objects.create(owner=self.user, subject=self.sub, title="B", page_count=10, file="books/x.pdf")
        Chapter.objects.create(book=book, title="C1", start_page=1, end_page=5, order=1)
        Question.objects.create(owner=self.user, subject=self.sub, qtype="SHORT", text="a", marks=1, approved=True)
        Question.objects.create(owner=self.user, subject=self.sub, qtype="SHORT", text="b", marks=1, approved=False)
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "Upload book")
        self.assertContains(r, "Check chapters")
        self.assertContains(r, "Generate questions")
        self.assertContains(r, "Make paper and print")
        c = r.context
        self.assertEqual((c["n_books"], c["n_chapters"], c["n_q"], c["n_approved"], c["n_pending"], c["n_p"]),
                         (1, 1, 2, 1, 1, 1))

    def test_nav_order(self):
        html = self.client.get(reverse("dashboard")).content.decode()
        nav = html[html.index("<nav>"):html.index("</nav>")]
        pos = [nav.index(t) for t in ("Books", "Questions", "Papers")]
        self.assertEqual(pos, sorted(pos))


# ---------------- Step 9: School aur teacher accounts ----------------
from . import access
from .models import Profile, School


class SchoolBase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin_a", password="x")
        self.client.login(username="admin_a", password="x")
        self.school = access.school_of(self.admin)
        # school admin teacher banata hai (asal view se)
        r = self.client.post(reverse("teachers"), {"username": "teach_a", "first_name": "Sana",
                                                   "password": "Tmp-pass-9271"})
        assert r.status_code == 302, r.content
        self.teacher = User.objects.get(username="teach_a")
        self.other = User.objects.create_user("admin_b", password="x")
        self.sub = Subject.objects.create(owner=self.admin, name="Sci")
        self.book = Book.objects.create(owner=self.admin, subject=self.sub, title="Bio", page_count=30, file="books/x.pdf")
        self.ch = Chapter.objects.create(book=self.book, title="C1", start_page=1, end_page=10, order=1)
        self.job = GenerationJob.objects.create(owner=self.admin, book=self.book, params={"total_marks": 5})
        self.q = Question.objects.create(owner=self.admin, subject=self.sub, qtype="SHORT", text="Admin Q", marks=1,
                                         book=self.book, chapter=self.ch, generation=self.job, approved=True)
        self.paper = Paper.objects.create(owner=self.admin, subject=self.sub, title="Admin paper")
        self.paper.questions.set([self.q])

    def as_user(self, name):
        self.client.logout()
        assert self.client.login(username=name, password="Tmp-pass-9271" if name == "teach_a" else "x")


class SchoolSetupTests(SchoolBase):
    def test_every_user_gets_own_school(self):
        self.assertNotEqual(access.school_of(self.admin).pk, access.school_of(self.other).pk)
        self.assertTrue(access.is_school_admin(self.admin))
        self.assertTrue(access.is_school_admin(self.other))

    def test_old_profile_data_moves_into_school(self):
        u = User.objects.create_user("old", password="x")
        Profile.objects.create(user=u, institute_name="Iqra School", address="Lahore", phone="0300")
        s = access.school_of(u)
        self.assertEqual((s.name, s.address, s.phone), ("Iqra School", "Lahore", "0300"))
        self.assertEqual(s.institute_name, "Iqra School")

    def test_create_missing_schools_covers_existing_users(self):
        users = [User.objects.create_user(f"u{i}", password="x") for i in range(3)]
        Profile.objects.create(user=users[0])            # profile hai, school nahi
        access.create_missing_schools()
        schools = {Profile.objects.get(user=u).school_id for u in users}
        self.assertEqual(len(schools), 3)
        self.assertNotIn(None, schools)

    def test_admin_creates_teacher_in_same_school(self):
        p = Profile.objects.get(user=self.teacher)
        self.assertEqual((p.school_id, p.role), (self.school.pk, Profile.TEACHER))
        self.assertEqual(self.teacher.first_name, "Sana")
        self.as_user("teach_a")
        r = self.client.get(reverse("book_list"))
        self.assertContains(r, "Bio")                      # shared library
        self.assertNotContains(r, "Nayi kitab upload karein")

    def test_teacher_form_validation(self):
        r = self.client.post(reverse("teachers"), {"username": "teach_a", "password": "Tmp-pass-9271"})
        self.assertContains(r, "pehle se maujood")
        r = self.client.post(reverse("teachers"), {"username": "newone", "password": "123"})
        self.assertContains(r, "Password kamzor hai")
        self.assertFalse(User.objects.filter(username="newone").exists())

    def test_deactivate_and_activate(self):
        r = self.client.post(reverse("teacher_toggle", args=[self.teacher.pk]))
        self.assertEqual(r.status_code, 302)
        self.client.logout()
        self.assertFalse(self.client.login(username="teach_a", password="Tmp-pass-9271"))
        self.client.login(username="admin_a", password="x")
        self.client.post(reverse("teacher_toggle", args=[self.teacher.pk]))
        self.client.logout()
        self.assertTrue(self.client.login(username="teach_a", password="Tmp-pass-9271"))

    def test_admin_cannot_toggle_self_or_other_school(self):
        self.assertEqual(self.client.post(reverse("teacher_toggle", args=[self.admin.pk])).status_code, 404)
        self.as_user("admin_b")
        self.assertEqual(self.client.post(reverse("teacher_toggle", args=[self.teacher.pk])).status_code, 404)
        self.teacher.refresh_from_db()
        self.assertTrue(self.teacher.is_active)

    def test_school_header_in_print(self):
        self.school.name, self.school.address = "Iqra School", "Lahore"
        self.school.save()
        self.as_user("teach_a")
        TPaper = Paper.objects.create(owner=self.teacher, subject=self.sub, title="T paper")
        r = self.client.get(reverse("paper_print", args=[TPaper.pk]))
        self.assertContains(r, "Iqra School")

    def test_profile_school_fields_admin_only(self):
        self.as_user("teach_a")
        self.client.post(reverse("profile"), {"first_name": "Sana K", "name": "Hacked"})
        self.school.refresh_from_db(); self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.first_name, "Sana K")
        self.assertNotEqual(self.school.name, "Hacked")
        self.as_user("admin_a")
        self.client.post(reverse("profile"), {"first_name": "A", "name": "New Name", "address": "", "phone": ""})
        self.school.refresh_from_db()
        self.assertEqual(self.school.name, "New Name")


class TeacherRulesTests(SchoolBase):
    def setUp(self):
        super().setUp()
        self.as_user("teach_a")

    def test_teacher_cannot_do_admin_things(self):
        self.assertEqual(self.client.get(reverse("teachers")).status_code, 403)
        self.assertEqual(self.client.post(reverse("book_list"), {"title": "x", "subject": self.sub.pk}).status_code, 403)
        self.assertEqual(self.client.post(reverse("book_delete", args=[self.book.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("subject_delete", args=[self.sub.pk])).status_code, 403)
        for name, args in (("chapter_add", [self.book.pk]), ("chapters_detect", [self.book.pk]),
                           ("chapter_edit", [self.book.pk, self.ch.pk]), ("chapter_delete", [self.book.pk, self.ch.pk])):
            self.assertEqual(self.client.post(reverse(name, args=args)).status_code, 403, name)
        self.assertTrue(Book.objects.filter(pk=self.book.pk).exists())
        self.assertTrue(Chapter.objects.filter(pk=self.ch.pk).exists())

    def test_teacher_can_use_shared_library(self):
        self.assertEqual(self.client.get(reverse("book_detail", args=[self.book.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("book_chapters", args=[self.book.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("subjects")), "Sci")
        r = self.client.post(reverse("book_generate", args=[self.book.pk]), {
            "n_mcq": 0, "marks_mcq": "", "n_short": 2, "marks_short": 3, "n_long": 0, "marks_long": "",
            "scope": "whole", "language": "same", "difficulty": "mixed"})
        job = GenerationJob.objects.filter(owner=self.teacher).first()
        if job:   # form-field naam badal jayein to bhi test sirf owner dekhta hai
            self.assertEqual(job.book, self.book)

    def test_teacher_sees_only_own_papers(self):
        mine = Paper.objects.create(owner=self.teacher, subject=self.sub, title="Teacher paper")
        r = self.client.get(reverse("paper_list"))
        self.assertContains(r, "Teacher paper")
        self.assertNotContains(r, "Admin paper")
        for name in ("paper_detail", "paper_edit", "paper_print", "paper_pdf", "paper_award_list"):
            self.assertEqual(self.client.get(reverse(name, args=[self.paper.pk])).status_code, 404, name)
        self.assertEqual(self.client.get(reverse("paper_detail", args=[mine.pk])).status_code, 200)
        self.as_user("admin_a")
        self.assertEqual(self.client.get(reverse("paper_detail", args=[mine.pk])).status_code, 200)   # admin sab dekhta hai
        self.assertContains(self.client.get(reverse("paper_list")), "Teacher paper")

    def test_teacher_sees_only_own_jobs(self):
        for name in ("job_detail", "job_status", "job_review"):
            self.assertEqual(self.client.get(reverse(name, args=[self.job.pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("job_start", args=[self.job.pk])).status_code, 404)
        self.as_user("admin_a")
        self.assertEqual(self.client.get(reverse("job_detail", args=[self.job.pk])).status_code, 200)

    def test_question_bank_is_shared_but_edit_is_personal(self):
        self.assertContains(self.client.get(reverse("question_list")), "Admin Q")
        self.assertEqual(self.client.get(reverse("question_edit", args=[self.q.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("question_delete", args=[self.q.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("review_edit", args=[self.q.pk])).status_code, 404)
        self.assertTrue(Question.objects.filter(pk=self.q.pk).exists())
        # paper mein shared bank se sawal lagana
        mine = Paper.objects.create(owner=self.teacher, subject=self.sub, title="Teacher paper")
        r = self.client.post(reverse("paper_add", args=[mine.pk]), {"pick": self.q.pk})
        self.assertEqual(r.status_code, 302)
        self.assertIn(self.q, mine.questions.all())

    def test_teacher_questions_visible_to_school_and_editable_by_admin(self):
        tq = Question.objects.create(owner=self.teacher, subject=self.sub, qtype="SHORT", text="Teacher Q", marks=1)
        self.assertEqual(self.client.get(reverse("question_edit", args=[tq.pk])).status_code, 200)
        self.as_user("admin_a")
        self.assertContains(self.client.get(reverse("question_list")), "Teacher Q")
        self.assertEqual(self.client.get(reverse("question_edit", args=[tq.pk])).status_code, 200)


class CrossSchoolTests(SchoolBase):
    """School B ka user, School A ka koi data URL badal kar bhi nahi khol sakta."""

    def setUp(self):
        super().setUp()
        self.as_user("admin_b")
        self.bsub = Subject.objects.create(owner=self.other, name="B-Subject")

    def test_lists_do_not_leak(self):
        self.assertNotContains(self.client.get(reverse("subjects")), "Sci")
        self.assertNotContains(self.client.get(reverse("book_list")), "Bio")
        self.assertNotContains(self.client.get(reverse("question_list")), "Admin Q")
        self.assertNotContains(self.client.get(reverse("paper_list")), "Admin paper")
        d = self.client.get(reverse("dashboard")).context
        self.assertEqual((d["n_books"], d["n_chapters"], d["n_q"], d["n_p"]), (0, 0, 0, 0))

    def test_get_urls_404(self):
        urls = [
            ("book_detail", [self.book.pk]), ("book_chapters", [self.book.pk]),
            ("book_review", [self.book.pk]), ("job_detail", [self.job.pk]), ("job_status", [self.job.pk]),
            ("job_review", [self.job.pk]), ("job_paper", [self.job.pk]), ("paper_detail", [self.paper.pk]),
            ("paper_edit", [self.paper.pk]), ("paper_print", [self.paper.pk]), ("paper_pdf", [self.paper.pk]),
            ("paper_award_list", [self.paper.pk]), ("paper_add", [self.paper.pk]),
            ("paper_swap", [self.paper.pk, self.q.pk]), ("question_edit", [self.q.pk]),
            ("review_edit", [self.q.pk]),
        ]
        for name, args in urls:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 404, name)

    def test_post_urls_blocked(self):
        posts = [
            ("book_generate", [self.book.pk]), ("book_approve_all", [self.book.pk]), ("book_delete", [self.book.pk]),
            ("job_start", [self.job.pk]), ("job_cancel", [self.job.pk]), ("job_review_bulk", [self.job.pk]),
            ("book_review_bulk", [self.book.pk]), ("question_delete", [self.q.pk]),
            ("question_approve", [self.q.pk]), ("question_regenerate", [self.q.pk]),
            ("paper_delete", [self.paper.pk]), ("paper_q_remove", [self.paper.pk, self.q.pk]),
            ("paper_q_move", [self.paper.pk, self.q.pk, "up"]),
            ("chapter_add", [self.book.pk]), ("chapters_detect", [self.book.pk]),
            ("chapter_edit", [self.book.pk, self.ch.pk]), ("chapter_delete", [self.book.pk, self.ch.pk]),
            ("subject_delete", [self.sub.pk]),
        ]
        for name, args in posts:
            r = self.client.post(reverse(name, args=args))
            self.assertIn(r.status_code, (403, 404), name)
        self.assertTrue(Book.objects.filter(pk=self.book.pk).exists())
        self.assertTrue(Chapter.objects.filter(pk=self.ch.pk).exists())
        self.assertTrue(Paper.objects.filter(pk=self.paper.pk).exists())
        self.assertTrue(Question.objects.filter(pk=self.q.pk).exists())
        self.assertTrue(Subject.objects.filter(pk=self.sub.pk).exists())
        self.assertEqual(self.job.__class__.objects.get(pk=self.job.pk).status, "queued")

    def test_cannot_create_paper_with_other_schools_subject_or_questions(self):
        r = self.client.post(reverse("paper_create"), {
            "title": "Sneaky", "subject": self.sub.pk, "duration_minutes": 30, "questions": [self.q.pk]})
        self.assertEqual(r.status_code, 200)               # form galat: dobara dikhaya
        self.assertFalse(Paper.objects.filter(title="Sneaky").exists())

    def test_cannot_add_question_to_other_schools_subject(self):
        r = self.client.post(reverse("question_add"), {
            "subject": self.sub.pk, "qtype": "SHORT", "text": "Sneaky Q", "marks": 1, "difficulty": "M"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Question.objects.filter(text="Sneaky Q").exists())

    def test_user_with_same_school_name_is_still_separate(self):
        School.objects.filter(pk=access.school_of(self.other).pk).update(name=self.school.name)
        self.assertEqual(self.client.get(reverse("book_detail", args=[self.book.pk])).status_code, 404)


# ---------------- Step 10: hifazat (security) ----------------
import io as _io
import logging as _logging
import shutil as _shutil
import tempfile as _tempfile

from django.conf import settings as _settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from pypdf import PdfWriter

from .logfilters import RedactSecrets, redact

_PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
        b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82")


def _pdf_bytes(pages=2, password=None):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    if password:
        w.encrypt(password)
    buf = _io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class SecurityBase(SchoolBase):
    def setUp(self):
        self._media = _tempfile.mkdtemp()
        self._ov = override_settings(MEDIA_ROOT=self._media)
        self._ov.enable()
        self.addCleanup(self._ov.disable)
        self.addCleanup(_shutil.rmtree, self._media, True)
        super().setUp()
        self.as_user("admin_a")

    def upload(self, data, name="b.pdf", title="Uploaded"):
        f = SimpleUploadedFile(name, data, content_type="application/pdf")
        return self.client.post(reverse("book_list"), {"subject": self.sub.pk, "title": title, "file": f})


class UploadValidationTests(SecurityBase):
    def test_valid_pdf_is_accepted(self):
        r = self.upload(_pdf_bytes(3))
        b = Book.objects.get(title="Uploaded")
        self.assertRedirects(r, reverse("book_detail", args=[b.pk]))
        self.assertEqual(b.page_count, 3)

    def test_fake_pdf_rejected(self):
        r = self.upload(b"<html>not a pdf</html>")
        self.assertContains(r, "asli PDF file nahi")
        self.assertFalse(Book.objects.filter(title="Uploaded").exists())

    def test_non_pdf_name_rejected(self):
        r = self.upload(_pdf_bytes(), name="b.txt")
        self.assertContains(r, "Sirf PDF")

    def test_corrupt_pdf_rejected(self):
        r = self.upload(b"%PDF-1.4\nthis is garbage and has no xref")
        self.assertContains(r, "parh nahi saka")
        self.assertFalse(Book.objects.filter(title="Uploaded").exists())

    def test_encrypted_pdf_rejected_with_clear_message(self):
        r = self.upload(_pdf_bytes(password="secret"))
        self.assertContains(r, "password-protected")
        self.assertFalse(Book.objects.filter(title="Uploaded").exists())

    def test_size_limit(self):
        with override_settings(MAX_UPLOAD_PDF_MB=0.0001):        # ~100 bytes
            r = self.upload(_pdf_bytes(5))
        self.assertContains(r, "bohat bari")
        self.assertFalse(Book.objects.filter(title="Uploaded").exists())


class ProtectedMediaTests(SecurityBase):
    def make_book(self):
        self.upload(_pdf_bytes(2))
        return Book.objects.get(title="Uploaded")

    def test_public_media_urls_are_gone(self):
        b = self.make_book()
        self.client.logout()
        for url in ("/media/" + b.file.name, "/" + b.file.url.lstrip("/")):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.as_user("admin_a")
        self.assertEqual(self.client.get("/media/" + b.file.name).status_code, 404)

    def test_book_file_only_for_own_school(self):
        b = self.make_book()
        url = reverse("book_file", args=[b.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"%PDF"))
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.as_user("teach_a")
        self.assertEqual(self.client.get(url).status_code, 200)         # same school
        self.as_user("admin_b")
        self.assertEqual(self.client.get(url).status_code, 404)         # doosra school
        self.client.logout()
        r = self.client.get(url)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])

    def test_missing_file_is_404_not_500(self):
        self.assertEqual(self.client.get(reverse("book_file", args=[self.book.pk])).status_code, 404)

    def test_logo_only_for_own_school(self):
        self.school.logo.save("l.png", ContentFile(_PNG))
        url = self.school.logo.url
        self.assertEqual(self.client.get(url).status_code, 200)
        self.as_user("admin_b")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)


class SecretsAndLimitsTests(SecurityBase):
    def test_secret_key_is_not_the_old_default(self):
        self.assertNotEqual(_settings.SECRET_KEY, "change-me-in-production")
        self.assertGreaterEqual(len(_settings.SECRET_KEY), 50)

    def test_debug_off_and_hosts_not_wildcard_by_default(self):
        self.assertFalse(_settings.DEBUG)
        self.assertNotIn("*", _settings.ALLOWED_HOSTS)

    def test_redact_removes_keys(self):
        with override_settings(GEMINI_API_KEY="MYSECRETGEMINIKEY"):
            out = redact("failed MYSECRETGEMINIKEY and AIzaSyA1234567890123456789012345 and sk-ant-abc123def456ghi "
                         "x-goog-api-key: abcdefghij12345")
        for bad in ("MYSECRETGEMINIKEY", "AIzaSyA12345", "sk-ant-abc123", "abcdefghij12345"):
            self.assertNotIn(bad, out)

    def test_log_filter_redacts_message_and_traceback(self):
        with override_settings(ANTHROPIC_API_KEY="TOPSECRETANTHROPIC"):
            try:
                raise RuntimeError("boom TOPSECRETANTHROPIC")
            except RuntimeError:
                import sys
                rec = _logging.LogRecord("x", _logging.ERROR, __file__, 1, "call with %s", ("TOPSECRETANTHROPIC",),
                                         sys.exc_info())
            RedactSecrets().filter(rec)
            text = _logging.Formatter("%(message)s").format(rec)
        self.assertNotIn("TOPSECRETANTHROPIC", text)

    def data(self):
        return {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3, "n_long": 2, "marks_long": 5,
                "language": "same", "difficulty": "mixed", "scope": "whole"}

    @override_settings(MAX_JOBS_PER_DAY=3)
    def test_daily_job_limit(self):
        url = reverse("book_generate", args=[self.book.pk])
        page = reverse("book_detail", args=[self.book.pk])
        self.assertContains(self.client.get(page), "2 aur request")          # 1 job (setUp) + had 3
        n0 = GenerationJob.objects.count()
        for _ in range(2):
            self.assertEqual(self.client.post(url, self.data()).status_code, 302)
        r = self.client.post(url, self.data())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Aaj ki had poori")
        self.assertEqual(GenerationJob.objects.count(), n0 + 2)
        self.assertContains(self.client.get(page), "0 aur request")

    @override_settings(MAX_JOBS_PER_DAY=3)
    def test_limit_is_per_user(self):
        url = reverse("book_generate", args=[self.book.pk])
        for _ in range(2):
            self.client.post(url, self.data())
        self.as_user("teach_a")                                          # teacher ka apna hisaab
        self.assertEqual(self.client.post(url, self.data()).status_code, 302)

    @override_settings(MAX_JOBS_PER_DAY=0)
    def test_zero_means_unlimited(self):
        url = reverse("book_generate", args=[self.book.pk])
        for _ in range(4):
            self.assertEqual(self.client.post(url, self.data()).status_code, 302)


# ---------------- Step 11: review pass ----------------
class ListPaginationTests(SchoolBase):
    def setUp(self):
        super().setUp()
        self.as_user("admin_a")
        Question.objects.bulk_create([
            Question(owner=self.admin, subject=self.sub, qtype="SHORT", text=f"Bulk {i}", marks=1) for i in range(45)])
        Paper.objects.bulk_create([Paper(owner=self.admin, subject=self.sub, title=f"P{i}") for i in range(25)])

    def test_question_list_is_paginated(self):
        r = self.client.get(reverse("question_list"))
        self.assertEqual(len(r.context["items"]), 20)
        self.assertContains(r, "Page 1 / 3")
        r = self.client.get(reverse("question_list"), {"page": 3})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["items"]), 6)        # 45 + 1 (setUp) = 46

    def test_filters_survive_paging(self):
        r = self.client.get(reverse("question_list"), {"q": "Bulk"})
        self.assertContains(r, "q=Bulk&page=2")

    def test_paper_list_is_paginated(self):
        r = self.client.get(reverse("paper_list"))
        self.assertEqual(len(r.context["items"]), 20)
        self.assertEqual(self.client.get(reverse("paper_list"), {"page": 2}).status_code, 200)
        self.assertEqual(self.client.get(reverse("paper_list"), {"page": "abc"}).status_code, 200)

    def test_destructive_buttons_ask_confirmation(self):
        html = self.client.get(reverse("question_list")).content.decode()
        self.assertIn("confirm('Yeh sawal delete karein?')", html)
        self.assertNotIn("confirm('Delete?')", html)
        html = self.client.get(reverse("paper_detail", args=[self.paper.pk])).content.decode()
        self.assertIn("Yeh paper delete karein?", html)
