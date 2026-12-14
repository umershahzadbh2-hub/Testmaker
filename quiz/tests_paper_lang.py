"""Paper ki zaban (English / Urdu / dono) ke tests. Chalane ke liye: python manage.py test quiz.tests_paper_lang"""
from django.urls import reverse

from . import layout, paper_lang
from .tests_api_auth import auth
from .tests_api_bank import BankBase


class Q:
    def __init__(self, qtype, marks, text="Sawal kya hai?"):
        self.qtype, self.marks, self.text = qtype, marks, text
        self.options, self.correct, self.answer_note = [("A", "x"), ("B", "y")], "A", ""


class LabelTests(BankBase):
    def secs(self, lang):
        s = layout.build_sections([Q("MCQ", 1), Q("MCQ", 1), Q("SHORT", 2), Q("LONG", 5), Q("LONG", 3)])
        return paper_lang.apply(s, lang)

    def test_english_is_unchanged(self):
        s = self.secs("en")
        self.assertEqual((s[0]["title"], s[0]["instruction"], s[0]["rule"]), ("MCQs", "Q.1 Choose the correct option.", "(2 x 1 = 2)"))

    def test_urdu_headings_and_rules(self):
        s = self.secs("ur")
        self.assertEqual(s[0]["title"], "کثیر الانتخابی سوالات")
        self.assertEqual(s[0]["letter"], "الف")
        self.assertTrue(s[0]["instruction"].startswith("سوال نمبر 1 "))
        self.assertEqual(s[0]["rule"], "(2 × 1 = 2)")
        self.assertEqual(s[2]["rule"], "(کل نمبر: 8)")          # LONG mein alag marks

    def test_bilingual_has_both(self):
        s = self.secs("bi")
        self.assertEqual(s[1]["title"], "Short Questions / مختصر سوالات")
        self.assertEqual(s[1]["letter"], "B")
        L = paper_lang.labels("bi")
        self.assertEqual((L["dir"], L["subject"]), ("ltr", "Subject / مضمون"))

    def test_template_title_is_kept(self):
        s = layout.build_sections([Q("MCQ", 1)], titles={"MCQ": "Objective Type"})
        self.assertEqual(paper_lang.apply(s, "ur")[0]["title"], "Objective Type")

    def test_detect_and_normalize(self):
        self.assertEqual(paper_lang.detect(["پاکستان کا دارالحکومت کیا ہے؟", "What is 2+2?", "ہوا کیا ہے؟"]), "ur")
        self.assertEqual(paper_lang.detect(["What is it?", "ایک"]), "en")
        self.assertEqual(paper_lang.detect([]), "en")
        self.assertEqual((paper_lang.normalize("UR"), paper_lang.normalize("fr"), paper_lang.normalize(None)), ("ur", "", ""))


class PrintPageTests(BankBase):
    def link(self, **params):
        r = self.client.get(reverse("api_teacher_paper_print_link", args=[self.paper.pk]), params, **auth(self.t))
        return r

    def setUp(self):
        super().setUp()
        from .models import Paper
        self.paper = Paper.objects.create(owner=self.sana, subject=self.book.subject, title="T")
        self.paper.questions.add(self.q1, self.q2)

    def page(self, **params):
        j = self.link(**params).json()
        return self.client.get(j["url"]), j

    def test_default_is_english_ltr(self):
        r, j = self.page()
        self.assertEqual(j["lang"], "en")
        self.assertContains(r, 'dir="ltr"')
        self.assertContains(r, "Section A")

    def test_urdu_page_is_rtl_with_urdu_labels(self):
        r, j = self.page(lang="ur")
        self.assertEqual(j["lang"], "ur")
        self.assertContains(r, 'dir="rtl"')
        self.assertContains(r, "کثیر الانتخابی سوالات")
        self.assertContains(r, "پرچہ ختم شد")
        self.assertNotContains(r, "END OF PAPER")

    def test_bilingual_page(self):
        r, _ = self.page(lang="bi")
        self.assertContains(r, "MCQs / کثیر الانتخابی سوالات")
        self.assertContains(r, "Subject / مضمون")

    def test_bad_lang_is_400(self):
        self.assertEqual(self.link(lang="fr").status_code, 400)

    def test_urdu_questions_auto_detect(self):
        for q in self.paper.questions.all():
            q.text = "پاکستان کا دارالحکومت کیا ہے؟"
            q.save()
        r, j = self.page()
        self.assertEqual(j["lang"], "ur")
        self.assertContains(r, 'dir="rtl"')

    def test_award_list_stays_english(self):
        r, _ = self.page(type="award", lang="ur")
        self.assertContains(r, "Section A")
