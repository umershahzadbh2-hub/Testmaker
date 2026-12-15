"""Step 9: math aur science symbols. Chalane ke liye: python manage.py test quiz.tests_mathtext"""
from types import SimpleNamespace as NS

from django.contrib.auth.models import User
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import layout, mathtext as mt
from .models import Subject


class NotationTests(SimpleTestCase):
    def test_plain_text_untouched(self):
        self.assertEqual(mt.to_html("Plain text, 5 + 3 = 8"), "Plain text, 5 + 3 = 8")
        self.assertFalse(mt.has_markup("Plain text"))

    def test_html_is_escaped_and_newline(self):
        self.assertEqual(mt.to_html("a<b & c\nd"), "a&lt;b &amp; c<br>d")
        self.assertNotIn("<script>", mt.to_html("$<script>alert(1)</script>$"))

    def test_power_and_subscript(self):
        h = mt.to_html("$x^2 + y_1$")
        self.assertIn("x<sup>2</sup>", h)
        self.assertIn("y<sub>1</sub>", h)
        self.assertIn("x<sup>10</sup>", mt.to_html("$x^{10}$"))

    def test_fraction_and_root(self):
        self.assertIn('<span class="mfn">a+b</span><span class="mfd">2</span>', mt.to_html("$frac{a+b}{2}$"))
        self.assertIn('class="msr">√</span><span class="msv">x+1', mt.to_html("$sqrt{x+1}$"))
        self.assertIn('<sup class="mix">3</sup>', mt.to_html("$sqrt[3]{8}$"))

    def test_backslash_form_same_as_bare(self):
        self.assertEqual(mt.to_html("\\(\\frac{1}{2}\\)"), mt.to_html("$frac{1}{2}$"))
        self.assertEqual(mt.to_html("$\\pi r^2$"), mt.to_html("$pi r^2$"))

    def test_symbols(self):
        self.assertIn("a ≤ b", mt.to_html("$a <= b$"))
        self.assertIn("3 × 4", mt.to_html("$3 times 4$"))
        self.assertIn("x → 0", mt.to_html("$x -> 0$"))
        self.assertIn("30°", mt.to_html("$30^\\circ$"))          # degree upar nahi chadhta

    def test_chemistry(self):
        self.assertEqual(mt.to_plain("ce{H2O}"), "H₂O")
        self.assertEqual(mt.to_plain("ce{2H2 + O2 -> 2H2O}"), "2H₂ + O₂ → 2H₂O")
        self.assertEqual(mt.to_plain("ce{Ca(OH)2}"), "Ca(OH)₂")
        self.assertEqual(mt.to_plain("ce{SO4^2-}"), "SO₄²⁻")
        self.assertEqual(mt.to_plain("ce{Na+ + Cl- -> NaCl}"), "Na⁺ + Cl⁻ → NaCl")
        self.assertEqual(mt.to_plain("ce{Fe^3+}"), "Fe³⁺")
        self.assertEqual(mt.to_plain("\\ce{CO2}"), "CO₂")

    def test_dollar_amounts_stay_text(self):
        for t in ("It costs $5 and $10 today.", "Rs \\$5 only", "a $ b", "price $5-$10"):
            self.assertNotIn("mx", mt.to_html(t), t)
        self.assertEqual(mt.to_plain("Rs \\$5 only"), "Rs $5 only")

    def test_unclosed_stays_text(self):
        self.assertEqual(mt.to_plain("No ce{ closing"), "No ce{ closing")
        self.assertEqual(mt.to_plain("dice{ x"), "dice{ x")
        self.assertEqual(mt.to_plain("$x^2 no end"), "$x^2 no end")

    def test_plain_fallbacks(self):
        no_unicode = lambda ch: ord(ch) < 128
        self.assertEqual(mt.to_plain("$x^2$", no_unicode), "x^2")            # font mein ² na ho
        self.assertEqual(mt.to_plain("$sqrt{x+1}$", no_unicode), "sqrt(x+1)")
        self.assertEqual(mt.to_plain("$frac{a+b}{2}$"), "(a+b)/2")
        self.assertEqual(mt.to_plain("$pi$", no_unicode), "pi")


class RenderTests(SimpleTestCase):
    def test_reportlab_markup(self):
        out = mt.to_rl("$x^2$ ce{H2O} $a <= b$", "MathSym")
        self.assertIn("x<super>2</super>", out)
        self.assertIn("H<sub>2</sub>O", out)
        self.assertIn('<font name="MathSym">≤</font>', out)
        self.assertNotIn("≤", mt.to_rl("$a <= b$", None))                   # font na ho to ASCII
        self.assertIn("&lt;=", mt.to_rl("$a <= b$", None))

    def test_pasted_unicode_scripts_become_tags(self):
        out = mt.to_rl("H₂SO₄ and 10⁻³", "MathSym")
        self.assertIn("H<sub>2</sub>SO<sub>4</sub>", out)
        self.assertIn("10<super>-3</super>", out)
        for bad in "₂₄⁻³":
            self.assertNotIn(bad, out)

    def test_nested_scripts_do_not_break(self):
        mt.to_rl("$x^{a_b^c}$ $frac{x^2}{y_1}$ $sqrt{frac{1}{2}}$", "MathSym")   # exception na aaye


class TemplateFilterTests(TestCase):
    def render(self, tpl, **ctx):
        return Template("{% load mathfmt %}" + tpl).render(Context(ctx))

    def test_math_filter_is_safe(self):
        out = self.render("{{ t|math }}", t="$x^2$ <b>")
        self.assertIn("x<sup>2</sup>", out)
        self.assertIn("&lt;b&gt;", out)

    def test_mathplain_then_truncate(self):
        out = self.render("{{ t|mathplain|truncatechars:12 }}", t="ce{H2O} is water and more")
        self.assertTrue(out.startswith("H₂O is"))
        self.assertNotIn("ce{", out)

    def test_none_is_empty(self):
        self.assertEqual(self.render("{{ t|math }}", t=None), "")


class PreviewViewTests(TestCase):
    def setUp(self):
        User.objects.create_user("mt", password="x")

    def test_login_and_post_required(self):
        url = reverse("math_preview")
        self.assertEqual(self.client.post(url, {"text": "$x^2$"}).status_code, 302)
        self.client.login(username="mt", password="x")
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_preview_html(self):
        self.client.login(username="mt", password="x")
        r = self.client.post(reverse("math_preview"), {"text": "ce{H2O} $frac{1}{2}$"})
        html = r.json()["html"]
        self.assertIn("H<sub>2</sub>O", html)
        self.assertIn("mfrac", html)

    def test_question_form_has_toolbar(self):
        self.client.login(username="mt", password="x")
        Subject.objects.create(owner=User.objects.get(username="mt"), name="Math")   # subject ke baghair form nahi khulta
        self.assertContains(self.client.get(reverse("question_add")), 'id="mbar"')


class PdfTests(SimpleTestCase):
    def test_pdf_builds_with_formulas(self):
        from .pdf import build_paper_pdf
        q = lambda **k: NS(**{**dict(qtype="MCQ", marks=1, text="", option_a="", option_b="", option_c="", option_d="",
                                     correct="A", answer_note=""), **k},
                           options=[(c, k[f"option_{c.lower()}"]) for c in "ABCD" if k.get(f"option_{c.lower()}")])
        qs = [q(text="Value of $frac{a+b}{2}$ and $sqrt{25}$?", option_a="$pi r^2$", option_b="ce{H2O}", correct="B"),
              q(qtype="SHORT", marks=3, text="Solve $x^2 - 5x + 6 = 0$, $theta <= 30^\\circ$", answer_note="$x = 2$ or $x = 3$"),
              q(qtype="LONG", marks=5, text="Balance ce{2H2 + O2 -> 2H2O}. Pasted H₂SO₄ and 10⁻³.", answer_note="1) ce{Fe^3+}")]
        sections = layout.build_sections(qs)
        tot = layout.totals(sections)
        tpl = {"heading": "", "show_student_box": True, "show_marks_table": True, "instructions": "", "show_signatures": True}
        paper = NS(tpl=tpl, exam_name="T", title="Math", exam_date=None, subject="S", class_name="10",
                   duration_minutes=60, instructions="")
        prof = NS(logo=None, institute_name="School", address="", phone="")
        for key in (False, True):
            data = build_paper_pdf(paper, prof, "Teacher", sections, tot, key=key)
            self.assertTrue(data.startswith(b"%PDF"))
