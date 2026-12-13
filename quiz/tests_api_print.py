"""Phase T10: PDF, answer key, signed print-link ke tests. Chalane ke liye: python manage.py test quiz.tests_api_print"""
import time
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.files.base import ContentFile
from django.urls import reverse

from .models import Paper
from .tests_api_auth import PW, auth
from .tests_api_papers import PaperBase
from .views_api import PRINT_SALT

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82")
URDU_FONT = "quiz.pdf._urdu_font"


class PrintBase(PaperBase):
    def setUp(self):
        super().setUp()
        self.pk = self.paper(self.t, [self.q1.pk, self.q2.pk, self.q5.pk])

    def pdf(self, token, pk=None, **params):
        return self.client.get(reverse("api_teacher_paper_pdf", args=[pk or self.pk]), params, **auth(token))

    def link(self, token, pk=None, **params):
        return self.client.get(reverse("api_teacher_paper_print_link", args=[pk or self.pk]), params, **auth(token))

    def page_url(self, token, **params):
        r = self.link(token, **params)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["url"]


class PdfTests(PrintBase):
    def test_pdf_and_key(self):
        r = self.pdf(self.t)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn('filename="Mid_Term.pdf"', r["Content-Disposition"])
        k = self.pdf(self.t, key="1")
        self.assertTrue(k.content.startswith(b"%PDF"))
        self.assertIn('filename="Mid_Term_key.pdf"', k["Content-Disposition"])

    def test_urdu_paper_needs_print_page(self):
        self.q1.text = "یہ اردو سوال ہے؟"
        self.q1.save()
        with mock.patch(URDU_FONT, return_value=None):
            r = self.pdf(self.t)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "application/json")
            self.assertTrue(r.json()["needs_print_page"])
            self.assertEqual(self.pdf(self.t, key="1").json()["print_type"], "key")

    def test_empty_paper_clear_error(self):
        empty = self.paper(self.t, [])
        r = self.pdf(self.t, empty)
        self.assertEqual((r.status_code, r.json()["code"]), (400, "empty_paper"))

    def test_access(self):
        self.assertEqual(self.pdf(self.t2).status_code, 404)           # doosra teacher
        self.assertEqual(self.pdf(self.b).status_code, 404)            # doosra school
        self.assertEqual(self.pdf(self.a).status_code, 200)            # admin
        self.assertEqual(self.client.get(reverse("api_teacher_paper_pdf", args=[self.pk])).status_code, 401)


class PrintLinkTests(PrintBase):
    def test_link_opens_without_login_and_shows_paper(self):
        url = self.page_url(self.t, type="paper")
        self.assertNotIn("Bearer", url)
        r = self.client.get(url)                                       # koi Authorization nahi
        self.assertEqual(r.status_code, 200)
        self.assertIn("Mid Term", r.content.decode())
        self.assertEqual(r["Cache-Control"], "private, no-store")

    def test_key_and_award_pages(self):
        key = self.client.get(self.page_url(self.t, type="key")).content.decode()
        paper = self.client.get(self.page_url(self.t, type="paper")).content.decode()
        self.assertNotEqual(key, paper)
        self.assertEqual(self.client.get(self.page_url(self.t, type="award", rows=3)).status_code, 200)

    def test_rows_clamped_and_validated(self):
        for given, want in (("500", 100), ("0", 1), ("7", 7)):
            tok = self.page_url(self.t, type="award", rows=given).rstrip("/").rsplit("/", 1)[1]
            self.assertEqual(signing.loads(tok, salt=PRINT_SALT)["r"], want)
        self.assertEqual(self.link(self.t, type="award", rows="abc").status_code, 400)
        self.assertEqual(self.link(self.t, type="bad").status_code, 400)

    def test_expires_after_5_minutes(self):
        url = self.page_url(self.t)
        self.assertEqual(self.client.get(url).status_code, 200)
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 301):
            r = self.client.get(url)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.link(self.t).json()["expires_in"], 300)

    def test_other_salt_or_garbage_rejected(self):
        self.assertEqual(self.client.get(reverse("api_teacher_print_page", args=["junk"])).status_code, 403)
        bad = signing.dumps({"p": self.pk, "u": 1, "k": "paper", "r": 5, "s": "x"}, salt="teacher-api-v1")
        self.assertEqual(self.client.get(reverse("api_teacher_print_page", args=[bad])).status_code, 403)

    def test_password_change_or_deactivation_kills_link(self):
        url = self.page_url(self.t)
        self.sana.set_password("Another-Pass-9!")
        self.sana.save()
        self.assertEqual(self.client.get(url).status_code, 403)
        pk2 = self.paper(self.t2, [self.q2.pk])             # rida ka apna paper (doosre ka paper uska link nahi deta)
        r2 = self.link(self.t2, pk=pk2)
        self.assertEqual(r2.status_code, 200, r2.content)
        url2 = r2.json()["url"]
        rida = get_user_model().objects.get(username="rida")
        rida.is_active = False
        rida.save()
        self.assertEqual(self.client.get(url2).status_code, 403)

    def test_link_access_rules(self):
        self.assertEqual(self.link(self.t2).status_code, 404)
        self.assertEqual(self.link(self.b).status_code, 404)
        self.assertEqual(self.link(self.a).status_code, 200)

    def test_logo_via_signed_link_only(self):
        school = self.ali.profile.school
        school.logo.save("l.png", ContentFile(PNG))
        url = self.page_url(self.t)
        self.assertIn(url.rstrip("/").rsplit("/", 1)[1], self.client.get(url).content.decode())   # logo ka src isi token se
        r = self.client.get(url + "logo/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        self.assertEqual(self.client.get(reverse("api_teacher_print_logo", args=["junk"])).status_code, 403)
