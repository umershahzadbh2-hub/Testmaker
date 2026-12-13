"""Phase T8: question bank API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_bank"""
import json

from django.urls import reverse

from .models import Question, Subject
from .tests_api_auth import auth
from .tests_api_review import ReviewBase


class BankBase(ReviewBase):
    def setUp(self):
        super().setUp()
        self.sid = self.book.subject_id

    def post_q(self, token, **body):
        return self.client.post(reverse("api_teacher_questions"), data=json.dumps(body),
                                content_type="application/json", **auth(token))

    def mcq(self, **over):
        body = {"subject": self.sid, "qtype": "MCQ", "text": "Capital of Pakistan?", "options": {"A": "Lahore", "B": "Islamabad"},
                "correct": "B", "marks": 1, "difficulty": "E"}
        body.update(over)
        return body

    def bank(self, token, **params):
        return self.get("api_teacher_questions", token, **params)


class BankListTests(BankBase):
    def test_teacher_sees_whole_school_bank(self):
        r = self.bank(self.t).json()
        self.assertEqual(r["total"], 4)                         # q1,q2,q3 (sana) + qa (ali): school mein shared
        self.assertEqual({q["text"] for q in r["questions"]}, {"MCQ one?", "Short two?", "Approved three?", "Ali's question?"})
        self.assertEqual(r["subjects"][0]["name"], "Bio")
        self.assertEqual(r["questions"][0]["subject"]["name"], "Bio")

    def test_other_school_sees_nothing(self):
        self.assertEqual(self.bank(self.b).json()["total"], 0)

    def test_filters(self):
        self.assertEqual(self.bank(self.t, type="SHORT").json()["total"], 1)
        self.assertEqual(self.bank(self.t, approved="1").json()["total"], 1)
        self.assertEqual(self.bank(self.t, approved="0").json()["total"], 3)
        self.assertEqual(self.bank(self.t, chapter=self.c2.pk).json()["total"], 2)
        self.assertEqual(self.bank(self.t, book=self.book.pk).json()["total"], 4)
        self.assertEqual(self.bank(self.t, subject=self.sid).json()["total"], 4)
        self.assertEqual(self.bank(self.t, q="approved three").json()["total"], 1)
        self.assertEqual(self.bank(self.t, mine="1").json()["total"], 3)
        self.q1.difficulty = "H"
        self.q1.save()
        self.assertEqual(self.bank(self.t, level="h").json()["total"], 1)

    def test_bad_filters(self):
        for bad in ({"type": "X"}, {"level": "Z"}, {"approved": "yes"}, {"subject": "abc"}):
            self.assertEqual(self.bank(self.t, **bad).status_code, 400, bad)

    def test_paging(self):
        for i in range(25):
            self.mk(self.sana, self.j, f"extra {i}")
        r = self.bank(self.t).json()
        self.assertEqual((len(r["questions"]), r["pages"], r["total"]), (20, 2, 29))
        r2 = self.bank(self.t, page=2).json()
        self.assertEqual(len(r2["questions"]), 9)
        ids = {q["id"] for q in r["questions"]} | {q["id"] for q in r2["questions"]}
        self.assertEqual(len(ids), 29)

    def test_needs_login(self):
        self.assertEqual(self.client.get(reverse("api_teacher_questions")).status_code, 401)


class BankCreateTests(BankBase):
    def test_teacher_creates_mcq(self):
        r = self.post_q(self.t, **self.mcq())
        self.assertEqual(r.status_code, 201, r.content)
        q = Question.objects.get(pk=r.json()["question"]["id"])
        self.assertEqual((q.owner, q.option_b, q.correct, q.difficulty, q.approved), (self.sana, "Islamabad", "B", "E", True))
        self.assertTrue(r.json()["question"]["can_edit"])

    def test_mcq_needs_two_options_and_correct(self):
        r = self.post_q(self.t, **self.mcq(options={"A": "only"}))
        self.assertEqual(r.status_code, 400)
        r = self.post_q(self.t, **self.mcq(correct=""))
        self.assertEqual(r.status_code, 400)
        self.assertIn("Sahi jawab", r.json()["error"])
        self.assertEqual(Question.objects.filter(text="Capital of Pakistan?").count(), 0)

    def test_short_question_drops_stray_options(self):
        r = self.post_q(self.t, **self.mcq(qtype="SHORT", marks=3, answer_note="Islamabad"))
        self.assertEqual(r.status_code, 201, r.content)
        q = Question.objects.get(pk=r.json()["question"]["id"])
        self.assertEqual((q.qtype, q.option_a, q.correct, q.answer_note), ("SHORT", "", "", "Islamabad"))

    def test_bad_marks_text_and_qtype(self):
        self.assertEqual(self.post_q(self.t, **self.mcq(marks=0)).status_code, 400)
        self.assertEqual(self.post_q(self.t, **self.mcq(marks="abc")).status_code, 400)
        self.assertEqual(self.post_q(self.t, **self.mcq(text="  ")).status_code, 400)
        self.assertEqual(self.post_q(self.t, **self.mcq(qtype="ESSAY")).status_code, 400)

    def test_other_school_subject_rejected(self):
        osub = Subject.objects.create(owner=self.bilal, name="Chem2")
        r = self.post_q(self.t, **self.mcq(subject=osub.pk))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Question.objects.filter(text="Capital of Pakistan?").count(), 0)

    def test_can_save_unapproved(self):
        r = self.post_q(self.t, **self.mcq(approved=False))
        self.assertFalse(r.json()["question"]["approved"])

    def test_no_subject_gives_clear_message(self):
        tok = self.register("cara", "School C")["token"]
        r = self.post_q(tok, **self.mcq())
        self.assertEqual((r.status_code, r.json()["code"]), (400, "no_subject"))


class BankEditTests(BankBase):
    def put_bank(self, token, pk, **body):
        body["bank"] = True
        return self.put(token, pk, body)

    def test_change_type_and_options_in_bank_mode(self):
        r = self.put_bank(self.t, self.q1.pk, qtype="SHORT", answer_note="key", options={"A": "", "B": ""}, correct="")
        self.assertEqual(r.status_code, 200, r.content)
        self.q1.refresh_from_db()
        self.assertEqual((self.q1.qtype, self.q1.option_a, self.q1.correct), ("SHORT", "", ""))

    def test_bank_mode_allows_two_option_mcq_review_mode_does_not(self):
        r = self.put_bank(self.t, self.q1.pk, options={"C": "", "D": ""})
        self.assertEqual(r.status_code, 200, r.content)
        self.q1.refresh_from_db()
        self.assertEqual((self.q1.option_c, self.q1.option_d), ("", ""))
        # review wale (T7) form ko abhi bhi chaaron options chahiye
        r = self.put(self.t, self.q1.pk, {"text": "x?"})
        self.assertEqual(r.status_code, 400)

    def test_partial_edit_keeps_rest(self):
        r = self.put_bank(self.t, self.q3.pk, marks=4)
        self.assertEqual(r.status_code, 200, r.content)
        self.q3.refresh_from_db()
        self.assertEqual((self.q3.marks, self.q3.text, self.q3.option_a, self.q3.approved), (4, "Approved three?", "a", True))

    def test_subject_change_only_within_school(self):
        osub = Subject.objects.create(owner=self.bilal, name="Chem3")
        self.assertEqual(self.put_bank(self.t, self.q1.pk, subject=osub.pk).status_code, 400)
        mine = Subject.objects.create(owner=self.ali, name="Physics")
        self.assertEqual(self.put_bank(self.t, self.q1.pk, subject=mine.pk).status_code, 200)
        self.q1.refresh_from_db()
        self.assertEqual(self.q1.subject_id, mine.pk)

    def test_teacher_cannot_edit_or_delete_others_but_can_view(self):
        self.assertEqual(self.put_bank(self.t, self.qa.pk, text="hack").status_code, 404)
        self.assertEqual(self.client.delete(reverse("api_teacher_question", args=[self.qa.pk]), **auth(self.t)).status_code, 404)
        r = self.client.get(reverse("api_teacher_question", args=[self.qa.pk]), **auth(self.t))
        self.assertEqual((r.status_code, r.json()["question"]["can_edit"]), (200, False))

    def test_admin_edits_and_deletes_all(self):
        self.assertEqual(self.put_bank(self.a, self.q1.pk, text="by admin").status_code, 200)
        self.assertEqual(self.client.delete(reverse("api_teacher_question", args=[self.q1.pk]), **auth(self.a)).status_code, 200)
        self.assertFalse(Question.objects.filter(pk=self.q1.pk).exists())

    def test_other_school_cannot_touch(self):
        self.assertEqual(self.put_bank(self.b, self.q1.pk, text="hack").status_code, 404)
        self.assertEqual(self.client.get(reverse("api_teacher_question", args=[self.q1.pk]), **auth(self.b)).status_code, 404)

    def test_approve_toggle(self):
        url = reverse("api_teacher_question_approve", args=[self.q3.pk])
        r = self.client.post(url, data=json.dumps({"approved": False}), content_type="application/json", **auth(self.t))
        self.assertEqual((r.status_code, r.json()["question"]["approved"]), (200, False))
        r = self.client.post(url, **auth(self.t))
        self.assertTrue(r.json()["question"]["approved"])
        self.assertEqual(self.client.post(reverse("api_teacher_question_approve", args=[self.qa.pk]),
                                          data=json.dumps({"approved": False}), content_type="application/json",
                                          **auth(self.t)).status_code, 404)
