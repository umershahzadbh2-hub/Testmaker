"""Question bank import/export ka file wala hissa (quiz/qbank_io.py). Django database ki zaroorat nahi.
Chalane ke liye: python manage.py test quiz.tests_qbank_io"""
import io
from unittest import TestCase

from quiz import qbank_io as io_


def rec(**kw):
    base = {"question": "Capital of Pakistan?", "type": "MCQ", "option_a": "Lahore", "option_b": "Islamabad",
            "option_c": "Karachi", "option_d": "Quetta", "correct": "B", "marks": "1", "difficulty": "Easy"}
    base.update(kw)
    return base


class NormalizeTests(TestCase):
    def ok(self, **kw):
        d, errs = io_.normalize_row(rec(**kw))
        self.assertEqual(errs, [], errs)
        return d

    def bad(self, **kw):
        d, errs = io_.normalize_row(rec(**kw))
        self.assertIsNone(d)
        self.assertTrue(errs)
        return " ".join(errs)

    def test_valid_mcq(self):
        d = self.ok()
        self.assertEqual((d["qtype"], d["correct"], d["marks"], d["difficulty"]), ("MCQ", "B", 1, "E"))
        self.assertEqual(d["option_b"], "Islamabad")

    def test_correct_formats(self):
        for raw in ("b", "(B)", "b)", "2", "Islamabad", " B "):
            self.assertEqual(self.ok(correct=raw)["correct"], "B", raw)

    def test_correct_problems(self):
        self.assertIn("Correct", self.bad(correct=""))
        self.assertIn("samajh nahi", self.bad(correct="Z"))
        self.assertIn("khali", self.bad(correct="D", option_d=""))

    def test_mcq_needs_two_options_and_distinct(self):
        self.assertIn("Option A aur B", self.bad(option_a=""))
        self.assertIn("ek jaise", self.bad(option_a="Same", option_b="same"))

    def test_two_option_mcq_is_allowed(self):
        d = self.ok(option_c="", option_d="")
        self.assertEqual(d["option_c"], "")

    def test_type_guessed_when_blank(self):
        self.assertEqual(self.ok(type="")["qtype"], "MCQ")
        d, _ = io_.normalize_row({"question": "Explain osmosis."})
        self.assertEqual((d["qtype"], d["marks"]), ("SHORT", 2))

    def test_short_and_long_ignore_options_and_use_default_marks(self):
        d = self.ok(type="Long Answer", marks="", correct="B")
        self.assertEqual((d["qtype"], d["marks"], d["correct"], d["option_a"]), ("LONG", 5, "", ""))

    def test_bad_type_marks_level(self):
        self.assertIn("Type", self.bad(type="Essayy"))
        for m in ("0", "-1", "2.5", "abc", "inf", "5000"):
            self.assertIn("Marks", self.bad(marks=m), m)
        self.assertIn("Difficulty", self.bad(difficulty="tough"))

    def test_marks_like_excel_float(self):
        self.assertEqual(self.ok(marks="3.0")["marks"], 3)

    def test_empty_and_long_text(self):
        self.assertIn("khali", self.bad(question=""))
        self.assertIn("lamba", self.bad(question="x" * 3001))
        self.assertIn("lamba", self.bad(option_a="x" * 301))

    def test_multiple_errors_reported_together(self):
        msg = self.bad(correct="", marks="0", difficulty="zzz")
        for part in ("Correct", "Marks", "Difficulty"):
            self.assertIn(part, msg)


class ReadTests(TestCase):
    def csv_bytes(self, text, enc="utf-8"):
        return text.encode(enc)

    def test_csv_with_aliases_and_row_numbers(self):
        data = self.csv_bytes("Sawal,Level,Marks\nWhat is DNA?,hard,3\n\nWhat is RNA?,easy,2\n")
        rows = io_.read_table("q.csv", data)
        self.assertEqual([n for n, _ in rows], [2, 4])                 # khali line chhor di, number asli
        self.assertEqual(rows[0][1]["question"], "What is DNA?")
        self.assertEqual(rows[0][1]["difficulty"], "hard")

    def test_csv_bom_semicolon_and_urdu(self):
        text = "\ufeffQuestion;Type\nپاکستان کا دارالحکومت؟;Short\n"
        rows = io_.read_table("q.csv", text.encode("utf-8"))
        self.assertEqual(rows[0][1]["question"], "پاکستان کا دارالحکومت؟")
        self.assertEqual(rows[0][1]["type"], "Short")

    def test_csv_cp1252_fallback(self):
        rows = io_.read_table("q.csv", "Question\nCafé?\n".encode("cp1252"))
        self.assertEqual(rows[0][1]["question"], "Café?")

    def test_errors_for_bad_files(self):
        cases = [("q.xls", b"x", "xls"), ("q.pdf", b"x", ".xlsx"), ("q.csv", b"", "khali"),
                 ("q.csv", b"Foo,Bar\n1,2\n", "Question"), ("q.csv", b"Question\n", "koi sawal nahi"),
                 ("q.xlsx", b"not a zip", "khul nahi")]
        for name, data, word in cases:
            with self.assertRaises(io_.ImportFileError) as cm:
                io_.read_table(name, data)
            self.assertIn(word, str(cm.exception), name)

    def test_size_and_row_limits(self):
        with self.assertRaises(io_.ImportFileError):
            io_.read_table("q.csv", b"Question\n" + b"x\n" * 50, max_bytes=20)
        with self.assertRaises(io_.ImportFileError):
            io_.read_table("q.csv", b"Question\n" + b"x\n" * 11, max_rows=10)


class WriteTests(TestCase):
    class Q:
        qtype, text, option_a, option_b, option_c, option_d = "MCQ", "Q?", "a", "b", "", ""
        correct, answer_note, marks, difficulty = "A", "", 2, "H"

    def test_roundtrip_csv(self):
        rows = [io_.question_row(self.Q, "Bio")]
        rows[0][2] = "پاکستان؟ with, comma \"quote\""
        back = io_.read_table("x.csv", io_.build_csv(rows))
        n = io_.normalize_row(back[0][1])[0]
        self.assertEqual((n["subject"], n["qtype"], n["text"], n["marks"], n["difficulty"]),
                         ("Bio", "MCQ", rows[0][2], 2, "H"))

    def test_roundtrip_xlsx_and_template(self):
        for data in (io_.build_xlsx([io_.question_row(self.Q, "Bio")]), io_.build_template("xlsx")):
            back = io_.read_table("x.xlsx", data)
            self.assertTrue(all(io_.normalize_row(r)[1] == [] for _, r in back))

    def test_csv_template_all_rows_valid(self):
        back = io_.read_table("t.csv", io_.build_template("csv"))
        self.assertEqual(len(back), 3)
        self.assertTrue(all(io_.normalize_row(r)[1] == [] for _, r in back))

    def test_formula_text_is_neutralised_and_restored(self):
        evil = "=HYPERLINK(\"http://x\",\"click\")"
        rows = [io_.question_row(self.Q, "Bio")]
        rows[0][2] = evil
        csv_text = io_.build_csv(rows).decode("utf-8-sig")
        self.assertNotIn("\n=HYP", csv_text)
        self.assertIn("'=HYPERLINK", csv_text)
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(io_.build_xlsx(rows))).active
        cell = ws.cell(row=2, column=3)
        self.assertEqual(cell.data_type, "s")
        self.assertTrue(cell.value.startswith("'="))
        for name, data in (("x.csv", io_.build_csv(rows)), ("x.xlsx", io_.build_xlsx(rows))):
            self.assertEqual(io_.read_table(name, data)[0][1]["question"], evil)
