"""Phase T7: review API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_review

AI yahan kabhi nahi chalta: services.regenerate_question mock hota hai."""
import json
from unittest import mock

from django.urls import reverse

from . import services
from .models import Question
from .tests_api_auth import auth
from .tests_api_jobs import JobBase

REGEN = "quiz.services.regenerate_question"


class ReviewBase(JobBase):
    def setUp(self):
        super().setUp()
        self.j = self.job(owner=self.sana)                    # teacher sana ki job
        self.q1 = self.mk(self.sana, self.j, "MCQ one?", chapter=self.c1, approved=False)
        self.q2 = self.mk(self.sana, self.j, "Short two?", qtype="SHORT", chapter=self.c2, approved=False, marks=3)
        self.q3 = self.mk(self.sana, self.j, "Approved three?", chapter=self.c2, approved=True)
        self.ali_job = self.job(owner=self.ali)
        self.qa = self.mk(self.ali, self.ali_job, "Ali's question?", approved=False)

    def mk(self, owner, job, text, qtype="MCQ", chapter=None, approved=False, marks=1):
        kw = {}
        if qtype == "MCQ":
            kw = dict(option_a="a", option_b="b", option_c="c", option_d="d", correct="A")
        return Question.objects.create(owner=owner, subject=self.book.subject, qtype=qtype, text=text, marks=marks,
                                       book=self.book, chapter=chapter, generation=job, approved=approved, **kw)

    def put(self, token, pk, body):
        return self.client.put(reverse("api_teacher_question", args=[pk]), data=json.dumps(body),
                               content_type="application/json", **auth(token))

    def bulk(self, token, **body):
        return self.client.post(reverse("api_teacher_review_bulk"), data=json.dumps(body),
                                content_type="application/json", **auth(token))

    def review(self, token, **params):
        return self.get("api_teacher_review", token, **params)


class ReviewListTests(ReviewBase):
    def test_pending_default_and_counts(self):
        r = self.review(self.t, job=self.j.pk).json()
        self.assertEqual([q["text"] for q in r["questions"]], ["MCQ one?", "Short two?"])
        self.assertEqual((r["n_pending"], r["n_approved"], r["approved_marks"]), (2, 1, 1))
        self.assertTrue(r["questions"][0]["can_edit"])
        self.assertEqual(r["questions"][0]["options"]["A"], "a")
        self.assertEqual(r["questions"][0]["chapter"]["title"], "Chapter 1")

    def test_filters(self):
        r = self.review(self.t, job=self.j.pk, status="approved").json()
        self.assertEqual([q["text"] for q in r["questions"]], ["Approved three?"])
        r = self.review(self.t, job=self.j.pk, status="all", type="SHORT").json()
        self.assertEqual(r["total"], 1)
        r = self.review(self.t, job=self.j.pk, status="all", chapter=self.c2.pk).json()
        self.assertEqual(r["total"], 2)
        self.assertEqual(self.review(self.t, job=self.j.pk, status="x").status_code, 400)
        self.assertEqual(self.review(self.t).status_code, 400)

    def test_target_marks_from_job(self):
        self.j.params = {"total_marks": 35}
        self.j.save()
        self.assertEqual(self.review(self.t, job=self.j.pk).json()["target_marks"], 35)

    def test_teacher_cannot_open_others_job_admin_can(self):
        self.assertEqual(self.review(self.t, job=self.ali_job.pk).status_code, 404)
        self.assertEqual(self.review(self.a, job=self.j.pk).status_code, 200)

    def test_other_school_404(self):
        self.assertEqual(self.review(self.b, job=self.j.pk).status_code, 404)
        self.assertEqual(self.review(self.b, book=self.book.pk).status_code, 404)

    def test_book_scope_shows_only_editable(self):
        r = self.review(self.t, book=self.book.pk).json()
        self.assertEqual({q["text"] for q in r["questions"]}, {"MCQ one?", "Short two?"})
        self.assertEqual(self.review(self.a, book=self.book.pk).json()["total"], 3)

    def test_needs_login(self):
        self.assertEqual(self.client.get(reverse("api_teacher_review"), {"job": self.j.pk}).status_code, 401)


class ApproveTests(ReviewBase):
    def test_approve_one(self):
        r = self.act("api_teacher_question_approve", self.t, self.q1.pk)
        self.assertEqual(r.status_code, 200)
        self.q1.refresh_from_db()
        self.assertTrue(self.q1.approved)

    def test_cannot_approve_others_or_other_school(self):
        self.assertEqual(self.act("api_teacher_question_approve", self.t, self.qa.pk).status_code, 404)
        self.assertEqual(self.act("api_teacher_question_approve", self.b, self.q1.pk).status_code, 404)
        self.qa.refresh_from_db()
        self.assertFalse(self.qa.approved)

    def test_admin_can_approve_teachers_question(self):
        self.assertEqual(self.act("api_teacher_question_approve", self.a, self.q1.pk).status_code, 200)

    def test_bulk_needs_confirm(self):
        r = self.bulk(self.t, job=self.j.pk, action="approve_all")
        self.assertEqual((r.status_code, r.json()["code"]), (400, "confirm_needed"))
        self.assertEqual(Question.objects.filter(generation=self.j, approved=True).count(), 1)

    def test_bulk_approve_all(self):
        r = self.bulk(self.t, job=self.j.pk, action="approve_all", confirm=True)
        self.assertEqual((r.status_code, r.json()["changed"], r.json()["n_pending"]), (200, 2, 0))
        self.qa.refresh_from_db()
        self.assertFalse(self.qa.approved)

    def test_bulk_approve_chapter(self):
        r = self.bulk(self.t, job=self.j.pk, action="approve_chapter", chapter=self.c1.pk)
        self.assertEqual(r.json()["changed"], 1)
        self.q2.refresh_from_db()
        self.assertFalse(self.q2.approved)

    def test_bulk_delete_pending_keeps_approved(self):
        r = self.bulk(self.t, job=self.j.pk, action="delete_pending", confirm=True)
        self.assertEqual(r.json()["changed"], 2)
        self.assertTrue(Question.objects.filter(pk=self.q3.pk).exists())

    def test_bulk_other_school_and_bad_action(self):
        self.assertEqual(self.bulk(self.b, job=self.j.pk, action="approve_all", confirm=True).status_code, 404)
        self.assertEqual(self.bulk(self.t, job=self.j.pk, action="boom").status_code, 400)

    def test_book_approve_all(self):
        url = reverse("api_teacher_book_approve_all", args=[self.book.pk])
        self.assertEqual(self.client.post(url, **auth(self.t)).status_code, 400)
        r = self.client.post(url, data=json.dumps({"confirm": True}), content_type="application/json", **auth(self.t))
        self.assertEqual(r.json()["changed"], 2)                 # sirf apne (sana) 2; ali ka nahi
        self.qa.refresh_from_db()
        self.assertFalse(self.qa.approved)
        self.assertEqual(self.client.post(reverse("api_teacher_book_approve_all", args=[self.book.pk]),
                                          data=json.dumps({"confirm": True}), content_type="application/json",
                                          **auth(self.b)).status_code, 404)


class EditTests(ReviewBase):
    def test_edit_mcq(self):
        r = self.put(self.t, self.q1.pk, {"text": "New text?", "options": {"B": "bee"}, "correct": "b", "marks": 2, "difficulty": "H"})
        self.assertEqual(r.status_code, 200, r.content)
        self.q1.refresh_from_db()
        self.assertEqual((self.q1.text, self.q1.option_b, self.q1.option_a, self.q1.correct, self.q1.marks, self.q1.difficulty),
                         ("New text?", "bee", "a", "B", 2, "H"))
        self.assertFalse(self.q1.approved)

    def test_edit_and_approve(self):
        self.assertEqual(self.put(self.t, self.q1.pk, {"approve": True}).status_code, 200)
        self.q1.refresh_from_db()
        self.assertTrue(self.q1.approved)

    def test_mcq_without_correct_answer_rejected(self):
        r = self.put(self.t, self.q1.pk, {"correct": ""})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Sahi jawab", r.json()["error"])
        self.q1.refresh_from_db()
        self.assertEqual(self.q1.correct, "A")

    def test_mcq_missing_option_rejected(self):
        r = self.put(self.t, self.q1.pk, {"options": {"C": "  "}})
        self.assertEqual(r.status_code, 400)

    def test_bad_marks_and_difficulty(self):
        self.assertEqual(self.put(self.t, self.q1.pk, {"marks": 0}).status_code, 400)
        self.assertEqual(self.put(self.t, self.q1.pk, {"marks": "abc"}).status_code, 400)
        self.assertEqual(self.put(self.t, self.q1.pk, {"difficulty": "Z"}).status_code, 400)

    def test_short_question_edit_and_type_unchanged(self):
        r = self.put(self.t, self.q2.pk, {"text": "Short?", "answer_note": "key", "qtype": "MCQ"})
        self.assertEqual(r.status_code, 200, r.content)
        self.q2.refresh_from_db()
        self.assertEqual((self.q2.qtype, self.q2.answer_note), ("SHORT", "key"))

    def test_other_teacher_and_other_school_cannot_edit(self):
        self.assertEqual(self.put(self.t, self.qa.pk, {"text": "hack"}).status_code, 404)
        self.assertEqual(self.put(self.b, self.q1.pk, {"text": "hack"}).status_code, 404)
        self.qa.refresh_from_db()
        self.assertEqual(self.qa.text, "Ali's question?")

    def test_admin_can_edit_teachers_question_and_teacher_can_view_but_not_edit_admins(self):
        self.assertEqual(self.put(self.a, self.q1.pk, {"text": "by admin"}).status_code, 200)
        r = self.client.get(reverse("api_teacher_question", args=[self.qa.pk]), **auth(self.t))
        self.assertEqual(r.status_code, 200)                    # bank school mein shared: dekh sakta hai
        self.assertFalse(r.json()["question"]["can_edit"])

    def test_delete(self):
        r = self.client.delete(reverse("api_teacher_question", args=[self.q1.pk]), **auth(self.t))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Question.objects.filter(pk=self.q1.pk).exists())
        self.assertEqual(self.client.delete(reverse("api_teacher_question", args=[self.qa.pk]), **auth(self.t)).status_code, 404)
        self.assertTrue(Question.objects.filter(pk=self.qa.pk).exists())


class RegenerateTests(ReviewBase):
    def test_regenerate_ok(self):
        def fake(q):
            q.text, q.approved = "Fresh?", False
            q.save()
            return q
        with mock.patch(REGEN, side_effect=fake) as m:
            r = self.act("api_teacher_question_regenerate", self.t, self.q3.pk)
        self.assertEqual(r.status_code, 200, r.content)
        m.assert_called_once()
        self.assertEqual(r.json()["question"]["text"], "Fresh?")
        self.assertFalse(r.json()["question"]["approved"])

    def test_ai_error_is_clear_and_scrubbed(self):
        with mock.patch(REGEN, side_effect=services.AIError("quota khatam (429)")):
            r = self.act("api_teacher_question_regenerate", self.t, self.q1.pk)
        self.assertEqual((r.status_code, r.json()["code"]), (502, "ai_error"))
        self.assertIn("quota", r.json()["error"])

    def test_unexpected_crash_hides_details(self):
        with mock.patch(REGEN, side_effect=RuntimeError("secret-key-123")):
            r = self.act("api_teacher_question_regenerate", self.t, self.q1.pk)
        self.assertEqual(r.status_code, 502)
        self.assertNotIn("secret-key-123", r.content.decode())

    def test_not_allowed_for_others(self):
        with mock.patch(REGEN) as m:
            self.assertEqual(self.act("api_teacher_question_regenerate", self.t, self.qa.pk).status_code, 404)
            self.assertEqual(self.act("api_teacher_question_regenerate", self.b, self.q1.pk).status_code, 404)
        m.assert_not_called()
