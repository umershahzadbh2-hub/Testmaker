"""Phase T9: papers API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_papers"""
import json

from django.contrib.auth import get_user_model
from django.urls import reverse

from .models import Paper, Profile, Question
from .tests_api_auth import PW, auth
from .tests_api_review import ReviewBase

User = get_user_model()


class PaperBase(ReviewBase):
    def setUp(self):
        super().setUp()
        # ReviewBase: q1,q2 pending (sana), q3 approved (sana), qa pending (ali). Kuch aur approved sawal:
        self.q1.approved = self.q2.approved = True
        self.q1.save(); self.q2.save()
        self.q4 = self.mk(self.sana, self.j, "Spare MCQ?", chapter=self.c1, approved=True)
        self.q5 = self.mk(self.sana, self.j, "Long five?", qtype="LONG", chapter=self.c2, approved=True, marks=5)
        self.make_teacher("ali", "rida")
        self.t2 = self.login("rida").json()["token"]

    def send(self, method, name, token, args=None, body=None):
        fn = getattr(self.client, method)
        kw = {} if body is None else {"data": json.dumps(body), "content_type": "application/json"}
        return fn(reverse(name, args=args), **kw, **auth(token))

    def make(self, token, **body):
        body = {"title": "Mid Term", "subject": self.book.subject_id, **body}
        return self.send("post", "api_teacher_papers", token, body=body)

    def paper(self, token, ids):
        r = self.make(token, question_ids=ids)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["paper"]["id"]

    def detail(self, token, pk):
        return self.send("get", "api_teacher_paper", token, [pk])

    def texts(self, resp):
        return [[q["text"] for q in s["questions"]] for s in resp.json()["paper"]["sections"]]


class CreateTests(PaperBase):
    def test_create_with_questions(self):
        r = self.make(self.t, question_ids=[self.q1.pk, self.q2.pk, self.q5.pk], class_name="Class 5", exam_date="2026-12-20")
        self.assertEqual(r.status_code, 201, r.content)
        p = r.json()["paper"]
        self.assertEqual((p["n_questions"], p["total_marks"], p["class_name"], p["exam_date"]), (3, 9, "Class 5", "2026-12-20"))
        self.assertEqual([s["code"] for s in p["sections"]], ["MCQ", "SHORT", "LONG"])
        self.assertEqual(Paper.objects.get().owner, self.sana)

    def test_unapproved_or_foreign_question_rejected(self):
        for bad in (self.qa.pk, 99999):
            r = self.make(self.t, question_ids=[bad])
            self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(Paper.objects.count(), 0)
        self.assertEqual(self.make(self.b, question_ids=[self.q1.pk]).status_code, 400)

    def test_bad_ids_and_missing_fields(self):
        self.assertEqual(self.make(self.t, question_ids="1").status_code, 400)
        self.assertEqual(self.make(self.t, question_ids=["x"]).status_code, 400)
        self.assertEqual(self.make(self.t, title="").status_code, 400)
        self.assertEqual(self.make(self.t, subject=None).status_code, 400)
        self.assertEqual(self.make(self.t, exam_date="kal").status_code, 400)

    def test_random_count(self):
        r = self.make(self.t, random_count=2)
        self.assertEqual(r.json()["paper"]["n_questions"], 2)
        r = self.make(self.t, random_count=50)
        self.assertEqual(r.json()["paper"]["n_questions"], 5)       # sirf approved: q1..q5 (qa pending hai)


class ListDetailAccessTests(PaperBase):
    def test_list_and_filters(self):
        p1 = self.paper(self.t, [self.q1.pk])
        self.paper(self.t2, [self.q2.pk])
        r = self.send("get", "api_teacher_papers", self.t).json()
        self.assertEqual([p["id"] for p in r["papers"]], [p1])         # teacher sirf apne
        self.assertEqual(self.send("get", "api_teacher_papers", self.a).json()["total"], 2)   # admin sab
        self.assertEqual(self.send("get", "api_teacher_papers", self.b).json()["total"], 0)   # doosra school
        r = self.client.get(reverse("api_teacher_papers"), {"q": "mid"}, **auth(self.a)).json()
        self.assertEqual(r["total"], 2)
        r = self.client.get(reverse("api_teacher_papers"), {"subject": "abc"}, **auth(self.a))
        self.assertEqual(r.status_code, 400)

    def test_teacher_cannot_touch_others_paper_admin_can(self):
        pk = self.paper(self.t, [self.q1.pk, self.q5.pk])
        self.assertEqual(self.detail(self.t2, pk).status_code, 404)
        self.assertEqual(self.detail(self.b, pk).status_code, 404)
        self.assertEqual(self.detail(self.a, pk).status_code, 200)
        for method, name, args, body in (
                ("put", "api_teacher_paper", [pk], {"title": "x"}),
                ("delete", "api_teacher_paper", [pk], None),
                ("post", "api_teacher_paper_add", [pk], {"question_id": self.q4.pk}),
                ("post", "api_teacher_paper_remove", [pk, self.q1.pk], None),
                ("post", "api_teacher_paper_move", [pk, self.q1.pk, "down"], None),
                ("post", "api_teacher_paper_swap", [pk, self.q1.pk], {"new_id": self.q4.pk}),
                ("get", "api_teacher_paper_candidates", [pk], None)):
            self.assertEqual(self.send(method, name, self.t2, args, body).status_code, 404, name)
            self.assertEqual(self.send(method, name, self.b, args, body).status_code, 404, name)
        self.assertEqual(Paper.objects.get().questions.count(), 2)

    def test_detail_sections_marks_target(self):
        self.j.params = {"total_marks": 20}
        self.j.save()
        r = self.send("post", "api_teacher_job_paper", self.t, [self.j.pk], {"title": "Test 1"})
        self.assertEqual(r.status_code, 201, r.content)
        p = r.json()["paper"]
        self.assertEqual((p["total_marks"], p["target_marks"], p["differs"]), (1 + 3 + 1 + 1 + 5, 20, True))
        # job ke sawal: tarteeb chapter ke hisab se (Chapter 1: MCQ one, Spare; Chapter 2: Approved three)
        self.assertEqual(self.texts(r), [["MCQ one?", "Spare MCQ?", "Approved three?"], ["Short two?"], ["Long five?"]])
        d = self.detail(self.t, p["id"]).json()["paper"]
        self.assertEqual(d["sections"][0]["marks"], 3)
        self.assertEqual(d["sections"][0]["questions"][0]["options"]["A"], "a")
        self.assertEqual(d["sections"][2]["questions"][0]["chapter"]["title"], "Chapter 2")

    def test_needs_login(self):
        self.assertEqual(self.client.get(reverse("api_teacher_papers")).status_code, 401)


class FromJobTests(PaperBase):
    def test_only_approved_go_in_and_pending_reported(self):
        self.q4.approved = False
        self.q4.save()
        r = self.send("post", "api_teacher_job_paper", self.t, [self.j.pk], {})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["n_pending"], 1)
        self.assertEqual(r.json()["paper"]["n_questions"], 4)
        self.assertEqual(r.json()["paper"]["title"], "Biology - Test")
        self.assertEqual(Paper.objects.get().source_job, self.j)

    def test_no_approved_is_error(self):
        Question.objects.filter(generation=self.j).update(approved=False)
        r = self.send("post", "api_teacher_job_paper", self.t, [self.j.pk], {})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["code"], "no_approved")
        self.assertEqual(Paper.objects.count(), 0)

    def test_others_job_404(self):
        self.assertEqual(self.send("post", "api_teacher_job_paper", self.t, [self.ali_job.pk], {}).status_code, 404)
        self.assertEqual(self.send("post", "api_teacher_job_paper", self.b, [self.j.pk], {}).status_code, 404)
        self.assertEqual(self.send("post", "api_teacher_job_paper", self.a, [self.j.pk], {}).status_code, 201)


class EditTests(PaperBase):
    def test_put_changes_only_sent_fields(self):
        pk = self.paper(self.t, [self.q1.pk])
        r = self.send("put", "api_teacher_paper", self.t, [pk], {"title": "Final", "duration_minutes": 90, "exam_date": "2026-12-25"})
        self.assertEqual(r.status_code, 200, r.content)
        p = Paper.objects.get(pk=pk)
        self.assertEqual((p.title, p.duration_minutes, str(p.exam_date), p.exam_name), ("Final", 90, "2026-12-25", ""))
        self.send("put", "api_teacher_paper", self.t, [pk], {"exam_date": None})
        self.assertIsNone(Paper.objects.get(pk=pk).exam_date)
        self.assertEqual(Paper.objects.get(pk=pk).title, "Final")

    def test_put_validation(self):
        pk = self.paper(self.t, [self.q1.pk])
        self.assertEqual(self.send("put", "api_teacher_paper", self.t, [pk], {"title": ""}).status_code, 400)
        self.assertEqual(self.send("put", "api_teacher_paper", self.t, [pk], {"duration_minutes": "abc"}).status_code, 400)
        self.assertEqual(self.send("put", "api_teacher_paper", self.t, [pk], {"subject": 99999}).status_code, 400)

    def test_delete_keeps_questions(self):
        pk = self.paper(self.t, [self.q1.pk])
        self.assertEqual(self.send("delete", "api_teacher_paper", self.t, [pk]).status_code, 200)
        self.assertEqual(Paper.objects.count(), 0)
        self.assertTrue(Question.objects.filter(pk=self.q1.pk).exists())


class QuestionOpsTests(PaperBase):
    def setUp(self):
        super().setUp()
        self.pk = self.paper(self.t, [self.q1.pk, self.q3.pk, self.q2.pk])     # MCQ: q1,q3 ; SHORT: q2

    def add(self, qid):
        return self.send("post", "api_teacher_paper_add", self.t, [self.pk], {"question_id": qid})

    def test_add_only_approved_same_subject(self):
        r = self.add(self.q4.pk)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.texts(r)[0], ["MCQ one?", "Approved three?", "Spare MCQ?"])
        self.assertEqual(self.add(self.qa.pk).status_code, 404)              # pending
        self.assertEqual(self.add(self.q4.pk).status_code, 404)              # pehle se paper mein
        self.assertEqual(self.send("post", "api_teacher_paper_add", self.t, [self.pk], {}).status_code, 400)
        self.assertEqual(Paper.objects.get().questions.count(), 4)

    def test_unapproved_cannot_be_added(self):
        self.q4.approved = False
        self.q4.save()
        self.assertEqual(self.add(self.q4.pk).status_code, 404)

    def test_swap_same_type_keeps_position(self):
        r = self.send("post", "api_teacher_paper_swap", self.t, [self.pk, self.q1.pk], {"new_id": self.q4.pk})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.texts(r)[0], ["Spare MCQ?", "Approved three?"])
        self.assertFalse(Paper.objects.get().questions.filter(pk=self.q1.pk).exists())

    def test_swap_other_type_rejected(self):
        r = self.send("post", "api_teacher_paper_swap", self.t, [self.pk, self.q1.pk], {"new_id": self.q5.pk})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(Paper.objects.get().questions.count(), 3)
        self.assertEqual(self.send("post", "api_teacher_paper_swap", self.t, [self.pk, self.q1.pk], {}).status_code, 400)

    def test_remove_and_not_in_paper(self):
        r = self.send("post", "api_teacher_paper_remove", self.t, [self.pk, self.q1.pk])
        self.assertEqual(self.texts(r), [["Approved three?"], ["Short two?"]])
        self.assertTrue(Question.objects.filter(pk=self.q1.pk).exists())
        self.assertEqual(self.send("post", "api_teacher_paper_remove", self.t, [self.pk, self.q4.pk]).status_code, 404)

    def test_move_up_down_and_edges(self):
        r = self.send("post", "api_teacher_paper_move", self.t, [self.pk, self.q1.pk, "down"])
        self.assertEqual(self.texts(r)[0], ["Approved three?", "MCQ one?"])
        r = self.send("post", "api_teacher_paper_move", self.t, [self.pk, self.q1.pk, "down"])      # kinara: kuch nahi
        self.assertEqual(self.texts(r)[0], ["Approved three?", "MCQ one?"])
        r = self.send("post", "api_teacher_paper_move", self.t, [self.pk, self.q1.pk, "up"])
        self.assertEqual(self.texts(r)[0], ["MCQ one?", "Approved three?"])
        self.assertEqual(self.send("post", "api_teacher_paper_move", self.t, [self.pk, self.q1.pk, "left"]).status_code, 404)
        self.assertEqual(self.texts(self.detail(self.t, self.pk))[0], ["MCQ one?", "Approved three?"])

    def test_candidates(self):
        def g(**kw):
            return self.client.get(reverse("api_teacher_paper_candidates", args=[self.pk]), kw, **auth(self.t))
        r = g().json()
        self.assertEqual({q["text"] for q in r["questions"]}, {"Spare MCQ?", "Long five?"})   # paper ke bahar, approved
        self.assertEqual({q["text"] for q in g(swap=self.q1.pk).json()["questions"]}, {"Spare MCQ?"})
        self.assertEqual(g(type="LONG").json()["total"], 1)
        self.assertEqual(g(chapter=self.c2.pk).json()["total"], 1)
        self.assertEqual(g(q="spare").json()["total"], 1)
        self.assertEqual(g(type="X").status_code, 400)
        self.assertEqual(g(swap=self.q4.pk).status_code, 404)              # woh paper mein nahi
