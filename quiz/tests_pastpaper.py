"""Past paper upload ke tests. Chalane ke liye: python manage.py test quiz.tests_pastpaper"""
import json
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from . import pastpaper, services
from .models import Question, SchoolPreset
from .tests_api_auth import auth
from .tests_api_bank import BankBase

AI_REPLY = json.dumps({
    "pattern": {"title": "Biology Annual", "exam_name": "Annual 2025", "class_name": "9", "total_marks": 30,
                "duration_minutes": 90,
                "sections": [{"name": "A", "type": "MCQ", "count": 2, "attempt": 0, "marks_each": 1},
                             {"name": "B", "type": "SHORT", "count": 8, "attempt": 6, "marks_each": 2},
                             {"name": "C", "type": "LONG", "count": 3, "attempt": 2, "marks_each": 8}]},
    "questions": [
        {"type": "MCQ", "text": "Which organ pumps blood?", "options": {"A": "Lung", "B": "Heart", "C": "Liver", "D": "Kidney"},
         "correct": "B", "key_given": True, "marks": 1, "difficulty": "E"},
        {"type": "MCQ", "text": "Powerhouse of the cell is?", "options": {"A": "Nucleus", "B": "Mitochondria"},
         "correct": "", "marks": 1},
        {"type": "SHORT", "text": "Define osmosis briefly.", "answer": "Movement of water across a membrane.", "marks": 2},
        {"type": "LONG", "text": "Describe the human heart in detail.", "answer": "1. Four chambers", "marks": 8},
        {"type": "SHORT", "text": "Define osmosis briefly.", "marks": 2},      # dohra
        {"type": "TRUE", "text": "Kharab qisam ka sawal hai"},                  # radd
        {"type": "SHORT", "text": "Hi"},                                         # bohat chhota
    ]})


def pdf_file(name="p.pdf"):
    import io
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    w.write(buf)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="application/pdf")


class PureTests(BankBase):
    def test_parse_cleans_items_and_pattern(self):
        pattern, qs = pastpaper.parse(AI_REPLY)
        self.assertEqual([q["qtype"] for q in qs], ["MCQ", "MCQ", "SHORT", "LONG"])
        self.assertEqual(qs[1]["correct"], "A")                 # key nahi thi: A, key_given False
        self.assertFalse(qs[1]["key_given"])
        self.assertTrue(qs[0]["key_given"])
        self.assertEqual(len(pattern["sections"]), 3)

    def test_parse_bad_json_and_empty(self):
        for raw in ("", "not json", json.dumps({"questions": []}), json.dumps({"questions": [{"type": "X"}]})):
            with self.assertRaises(services.AIError):
                pastpaper.parse(raw)

    def test_preset_uses_attempt_counts(self):
        pattern, qs = pastpaper.parse(AI_REPLY)
        p = pastpaper.preset_preview(pattern, qs)
        self.assertEqual(p["counts"], {"MCQ": 2, "SHORT": 6, "LONG": 2})
        self.assertEqual(p["marks"], {"MCQ": 1, "SHORT": 2, "LONG": 8})
        self.assertEqual(p["total_marks"], 2 + 12 + 16)

    def test_preset_without_pattern_uses_questions(self):
        _, qs = pastpaper.parse(AI_REPLY)
        empty = pastpaper._pattern(None)
        self.assertEqual(pastpaper.preset_counts(empty, qs)[0], {"MCQ": 2, "SHORT": 1, "LONG": 1})


class ApiTests(BankBase):
    def go(self, token, file=None, **fields):
        body = {"subject": self.sid, **fields}
        if file is not False:
            body["file"] = file or pdf_file()
        with mock.patch.object(services, "_call_ai", return_value=AI_REPLY), \
                mock.patch.object(services, "key_problem", return_value=None):
            return self.client.post(reverse("api_teacher_past_paper"), body, **auth(token))

    def test_dry_run_saves_nothing(self):
        before = Question.objects.count()
        r = self.go(self.t)
        self.assertEqual(r.status_code, 200, r.content)
        j = r.json()
        self.assertTrue(j["dry_run"])
        self.assertEqual(j["total"], 4)
        self.assertEqual(Question.objects.count(), before)

    def test_import_saves_pending_questions(self):
        r = self.go(self.t, dry_run="0")
        j = r.json()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(j["imported"], 4)
        new = Question.objects.filter(text__in=["Which organ pumps blood?", "Describe the human heart in detail."])
        self.assertEqual(new.count(), 2)
        self.assertFalse(any(q.approved for q in new))
        self.assertEqual(Question.objects.get(text="Define osmosis briefly.").marks, 2)

    def test_second_import_skips_duplicates(self):
        self.go(self.t, dry_run="0")
        j = self.go(self.t, dry_run="0").json()
        self.assertEqual(j["imported"], 0)
        self.assertEqual(j["duplicates"], 4)

    def test_preset_only_for_school_admin(self):
        self.go(self.t, dry_run="0", make_preset="1")
        self.assertEqual(SchoolPreset.objects.count(), 0)        # teacher: preset nahi banta

    def test_admin_gets_preset_from_pattern(self):
        j = self.go(self.a, dry_run="0", make_preset="1", preset_name="Annual 9th").json()
        p = SchoolPreset.objects.get(pk=j["preset_id"])
        self.assertEqual((p.name, p.n_mcq, p.n_short, p.n_long), ("Annual 9th", 2, 6, 2))
        self.assertEqual((p.marks_mcq, p.marks_short, p.marks_long), (1, 2, 8))

    def test_errors(self):
        self.assertEqual(self.go(self.t, file=False).status_code, 400)                     # file nahi
        self.assertEqual(self.go(self.t, subject="").status_code, 400)                     # subject nahi
        self.assertEqual(self.go(self.t, file=SimpleUploadedFile("a.png", b"junk")).status_code, 400)   # kharab image
        self.assertEqual(self.go(self.b).status_code, 404)                                  # doosre school ka subject

    def test_ai_failure_is_502(self):
        with mock.patch.object(services, "_call_ai", side_effect=services.ai_error("quota")), \
                mock.patch.object(services, "key_problem", return_value=None):
            r = self.client.post(reverse("api_teacher_past_paper"), {"subject": self.sid, "file": pdf_file()}, **auth(self.t))
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()["code"], "ai_error")
