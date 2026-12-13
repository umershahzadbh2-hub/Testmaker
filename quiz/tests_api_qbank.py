"""Question bank Excel/CSV import-export (API + web) ke tests. Chalane ke liye: python manage.py test quiz.tests_api_qbank"""
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from . import qbank_io
from .models import Question, Subject
from .tests_api_auth import PW, auth
from .tests_api_bank import BankBase

HEADER = "Subject,Type,Question,Option A,Option B,Option C,Option D,Correct,Answer / Key points,Marks,Difficulty\n"
GOOD_MCQ = "Bio,MCQ,Which organ pumps blood?,Lung,Heart,Liver,Kidney,B,,1,Easy\n"
GOOD_SHORT = "Bio,Short,Define osmosis briefly.,,,,,,Movement of water across a membrane.,2,Medium\n"


def upload(content, name="q.csv"):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return SimpleUploadedFile(name, content, content_type="application/octet-stream")


class QbankBase(BankBase):
    def imp(self, token, content, name="q.csv", **fields):
        body = {"file": upload(content, name)}
        body.update(fields)
        return self.client.post(reverse("api_teacher_questions_import"), body, **auth(token))

    def export(self, token, **params):
        return self.client.get(reverse("api_teacher_questions_export"), params, **auth(token))


class ExportTests(QbankBase):
    def test_xlsx_export_has_whole_school_bank(self):
        r = self.export(self.t)
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r["Content-Type"])
        self.assertIn("attachment", r["Content-Disposition"])
        rows = qbank_io.read_table("x.xlsx", r.content)
        self.assertEqual({rec["question"] for _, rec in rows},
                         {"MCQ one?", "Short two?", "Approved three?", "Ali's question?"})

    def test_csv_export_and_filters(self):
        r = self.export(self.t, format="csv", type="SHORT")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r["Content-Type"])
        rows = qbank_io.read_table("x.csv", r.content)
        self.assertEqual([rec["question"] for _, rec in rows], ["Short two?"])

    def test_export_roundtrips_through_import_validation(self):
        r = self.export(self.t, format="csv")
        for _, rec in qbank_io.read_table("x.csv", r.content):
            self.assertEqual(qbank_io.normalize_row(rec)[1], [], rec)

    def test_other_school_gets_empty_file_not_ours(self):
        r = self.export(self.b)
        self.assertEqual(r.status_code, 200)
        with self.assertRaises(qbank_io.ImportFileError):          # sirf header
            qbank_io.read_table("x.xlsx", r.content)

    def test_bad_params(self):
        for bad in ({"format": "pdf"}, {"type": "X"}, {"level": "Z"}, {"approved": "yes"}, {"subject": "abc"}):
            self.assertEqual(self.export(self.t, **bad).status_code, 400, bad)

    def test_needs_login(self):
        self.assertEqual(self.client.get(reverse("api_teacher_questions_export")).status_code, 401)


class TemplateTests(QbankBase):
    def test_both_formats_download_and_are_valid(self):
        for fmt in ("xlsx", "csv"):
            r = self.get("api_teacher_questions_import_template", self.t, format=fmt)
            self.assertEqual(r.status_code, 200, fmt)
            rows = qbank_io.read_table(f"s.{fmt}", r.content)
            self.assertEqual(len(rows), 3)
        self.assertEqual(self.get("api_teacher_questions_import_template", self.t, format="doc").status_code, 400)

    def test_template_can_be_imported_when_subject_exists(self):
        Subject.objects.filter(pk=self.sid).update(name="Biology")
        r = self.get("api_teacher_questions_import_template", self.t, format="csv")
        before = Question.objects.count()
        res = self.imp(self.t, r.content)
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(Question.objects.count(), before + 3)


class ImportTests(QbankBase):
    def test_dry_run_saves_nothing(self):
        before = Question.objects.count()
        r = self.imp(self.t, HEADER + GOOD_MCQ + GOOD_SHORT, dry_run="1")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual((body["total"], body["valid"], body["imported"], body["errors_total"]), (2, 2, 0, 0))
        self.assertTrue(body["dry_run"])
        self.assertEqual(Question.objects.count(), before)

    def test_import_creates_owned_approved_questions(self):
        r = self.imp(self.t, HEADER + GOOD_MCQ + GOOD_SHORT)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["imported"], 2)
        q = Question.objects.get(text="Which organ pumps blood?")
        self.assertEqual((q.owner, q.qtype, q.correct, q.option_b, q.marks, q.difficulty, q.approved, q.subject_id),
                         (self.sana, "MCQ", "B", "Heart", 1, "E", True, self.sid))
        s = Question.objects.get(text="Define osmosis briefly.")
        self.assertEqual((s.qtype, s.correct, s.option_a, s.answer_note), ("SHORT", "", "", "Movement of water across a membrane."))

    def test_approved_flag_off(self):
        self.imp(self.t, HEADER + GOOD_MCQ, approved="0")
        self.assertFalse(Question.objects.get(text="Which organ pumps blood?").approved)

    def test_partial_import_reports_row_numbers(self):
        bad_mcq = "Bio,MCQ,No correct given?,A1,B1,,,,,1,Easy\n"
        bad_marks = "Bio,Short,Bad marks here,,,,,,,zero,Easy\n"
        r = self.imp(self.t, HEADER + GOOD_MCQ + bad_mcq + bad_marks)
        body = r.json()
        self.assertEqual((body["total"], body["imported"], body["errors_total"]), (3, 1, 2))
        self.assertEqual([e["row"] for e in body["errors"]], [3, 4])
        self.assertIn("Correct", body["errors"][0]["message"])
        self.assertIn("Marks", body["errors"][1]["message"])
        self.assertFalse(Question.objects.filter(text="No correct given?").exists())

    def test_duplicates_skipped_against_bank_and_within_file(self):
        rows = ("Bio,Short,MCQ one?,,,,,,,2,Easy\n"                       # bank mein pehle se hai
                "Bio,Short,Explain mitosis in detail.,,,,,,,2,Easy\n"
                "Bio,Short,Explain mitosis in detail,,,,,,,2,Easy\n")      # file ke andar dobara (full stop ka farq)
        body = self.imp(self.t, HEADER + rows).json()
        self.assertEqual((body["imported"], body["duplicates"], body["skipped_duplicates"]), (1, 2, 2))
        self.assertEqual(Question.objects.filter(text__startswith="Explain mitosis").count(), 1)

    def test_duplicates_kept_when_asked(self):
        body = self.imp(self.t, HEADER + "Bio,Short,MCQ one?,,,,,,,2,Easy\n", skip_duplicates="0").json()
        self.assertEqual((body["imported"], body["duplicates"], body["skipped_duplicates"]), (1, 1, 0))

    def test_subject_resolution(self):
        no_subject = "Short,Define osmosis one.,,,,,,,2,Easy\n"
        hdr = "Type,Question,Option A,Option B,Option C,Option D,Correct,Answer,Marks,Difficulty\n"
        body = self.imp(self.t, hdr + no_subject).json()                      # na file mein, na form mein
        self.assertEqual((body["imported"], body["errors_total"]), (0, 1))
        self.assertIn("Subject", body["errors"][0]["message"])
        body = self.imp(self.t, hdr + no_subject, subject=str(self.sid)).json()
        self.assertEqual(body["imported"], 1)
        body = self.imp(self.t, HEADER + "Chemistry,Short,Define an atom.,,,,,,,2,Easy\n").json()
        self.assertIn("Chemistry", body["errors"][0]["message"])
        self.assertEqual(body["imported"], 0)

    def test_other_schools_subject_is_hidden(self):
        other = Subject.objects.create(owner=self.bilal, name="Chem")
        self.assertEqual(self.imp(self.t, HEADER + GOOD_MCQ, subject=str(other.pk)).status_code, 404)
        r = self.imp(self.t, "Chem,Short,Define an atom.,,,,,,,2,Easy\n".join([HEADER, ""]))
        self.assertEqual(r.json()["imported"], 0)                              # 'Chem' sirf School B ka subject hai

    def test_xlsx_upload(self):
        data = qbank_io.build_xlsx([["Bio", "MCQ", "Xlsx question?", "a", "b", "", "", "A", "", 1, "Hard"]])
        r = self.imp(self.t, data, name="q.xlsx")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Question.objects.get(text="Xlsx question?").difficulty, "H")

    def test_bad_files(self):
        self.assertEqual(self.client.post(reverse("api_teacher_questions_import"), {}, **auth(self.t)).status_code, 400)
        for name, data in (("q.pdf", b"x"), ("q.xls", b"x"), ("q.csv", b""), ("q.csv", b"Foo\n1\n"), ("q.xlsx", b"junk")):
            r = self.imp(self.t, data, name=name)
            self.assertEqual(r.status_code, 400, name)
            self.assertIn(r.json()["code"], ("bad_file", "no_file"), name)

    def test_too_big_file_rejected(self):
        with self.settings(MAX_IMPORT_MB=0.0001):
            self.assertEqual(self.imp(self.t, HEADER + GOOD_MCQ * 20).status_code, 400)

    def test_needs_login(self):
        r = self.client.post(reverse("api_teacher_questions_import"), {"file": upload(HEADER + GOOD_MCQ)})
        self.assertEqual(r.status_code, 401)


class WebTests(QbankBase):
    def setUp(self):
        super().setUp()
        self.web = Client()
        self.assertTrue(self.web.login(username="sana", password=PW))

    def test_pages_open_and_export_downloads(self):
        self.assertEqual(self.web.get(reverse("question_import")).status_code, 200)
        self.assertContains(self.web.get(reverse("question_list")), "/questions/import/")
        r = self.web.get(reverse("question_export"), {"format": "csv"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("MCQ one?", r.content.decode("utf-8-sig"))
        self.assertEqual(self.web.get(reverse("question_import_template"), {"format": "xlsx"}).status_code, 200)

    def test_preview_then_import(self):
        url = reverse("question_import")
        r = self.web.post(url, {"file": upload(HEADER + GOOD_MCQ + "Bio,MCQ,,,,,,,,,\n"), "action": "preview",
                                "approved": "on", "skip_duplicates": "on"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["report"]["valid"], 1)
        self.assertEqual(r.context["report"]["errors_total"], 1)
        self.assertFalse(Question.objects.filter(text="Which organ pumps blood?").exists())
        r = self.web.post(url, {"file": upload(HEADER + GOOD_MCQ), "action": "import",
                                "approved": "on", "skip_duplicates": "on"})
        self.assertEqual(r.context["report"]["imported"], 1)
        self.assertTrue(Question.objects.filter(text="Which organ pumps blood?").exists())

    def test_login_required(self):
        anon = Client()
        for name in ("question_import", "question_export", "question_import_template"):
            self.assertEqual(anon.get(reverse(name)).status_code, 302, name)
