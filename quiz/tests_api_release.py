"""Phase T15: rate limit, gzip, log redaction aur security ke tests.
Chalane ke liye: python manage.py test quiz.tests_api_release"""
import gzip
import json

from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from .logfilters import redact
from .middleware import TeacherApiGzipMiddleware
from .tests_api_auth import ApiTestBase, PW, auth


class RateLimitTests(ApiTestBase):
    @override_settings(TEACHER_RATE_LIMITS={"register": (2, 3600)})
    def test_register_teesri_baar_429(self):
        for n in range(2):
            self.post("api_teacher_register", {"username": f"adm{n}", "password": PW, "school_name": f"S{n}"})
        r = self.post("api_teacher_register", {"username": "adm9", "password": PW, "school_name": "S9"})
        self.assertEqual(r.status_code, 429)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(r.json()["code"], "rate_limited")

    @override_settings(TEACHER_RATE_LIMITS={"login_ip": (3, 600)})
    def test_login_ip_had(self):
        codes = [self.post("api_teacher_login", {"username": "nobody", "password": "x"}).status_code for _ in range(5)]
        self.assertIn(429, codes)

    @override_settings(TEACHER_RATE_LIMITS={"register": (0, 0)})
    def test_zero_matlab_bila_had(self):
        for n in range(5):
            r = self.post("api_teacher_register", {"username": f"u{n}x", "password": PW, "school_name": f"Sch{n}"})
            self.assertEqual(r.status_code, 201, r.content)


class GzipTests(TestCase):
    def mw(self, resp):
        return TeacherApiGzipMiddleware(lambda request: resp)

    def call(self, path, resp, accept="gzip"):
        req = RequestFactory().get(path, HTTP_ACCEPT_ENCODING=accept)
        return self.mw(resp)(req)

    def big(self):
        return JsonResponse({"ok": True, "items": ["sawal " * 20] * 200})

    def test_bara_json_gzip(self):
        raw = self.big().content
        r = self.call("/api/teacher/papers/", self.big())
        self.assertEqual(r["Content-Encoding"], "gzip")
        self.assertEqual(gzip.decompress(r.content), raw)
        self.assertEqual(r["Content-Length"], str(len(r.content)))

    def test_chhota_jawab_nahi(self):
        r = self.call("/api/teacher/me/", JsonResponse({"ok": True}))
        self.assertFalse(r.has_header("Content-Encoding"))

    def test_gzip_na_manga_ho(self):
        r = self.call("/api/teacher/papers/", self.big(), accept="identity")
        self.assertFalse(r.has_header("Content-Encoding"))

    def test_pdf_aur_html_chhua_nahi(self):
        pdf = HttpResponse(b"%PDF" + b"x" * 5000, content_type="application/pdf")
        self.assertFalse(self.call("/api/teacher/papers/1/pdf/", pdf).has_header("Content-Encoding"))
        html = HttpResponse("<p>" + "x" * 5000, content_type="text/html")
        self.assertFalse(self.call("/api/teacher/print/abc/", html).has_header("Content-Encoding"))

    def test_baqi_site_nahi(self):
        r = self.call("/dashboard/", self.big())
        self.assertFalse(r.has_header("Content-Encoding"))


class RedactTests(TestCase):
    def test_bearer_token(self):
        out = redact("Authorization: Bearer abcDEF123456:1xyz:AAAA-bb")
        self.assertNotIn("abcDEF123456", out)

    def test_print_link_token(self):
        out = redact("GET /api/teacher/print/SECRETTOKEN:abc:sig/ 200")
        self.assertNotIn("SECRETTOKEN", out)
        self.assertIn("/api/teacher/print/***", out)

    def test_password_field(self):
        out = redact("{'password': 'Str0ng-pass-93', 'username': 'ali'}")
        self.assertNotIn("Str0ng-pass-93", out)
        self.assertIn("ali", out)

    def test_aam_text_waisa_hi(self):
        self.assertEqual(redact("job 12 mukammal"), "job 12 mukammal")


class SecurityTests(ApiTestBase):
    def test_bina_token_401_aur_no_store(self):
        for name in ("api_teacher_me", "api_teacher_dashboard", "api_teacher_books", "api_teacher_papers",
                     "api_teacher_questions", "api_teacher_jobs", "api_teacher_teachers", "api_teacher_school"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 401, name)
            self.assertIn("no-store", r["Cache-Control"], name)

    def test_galat_token_401(self):
        r = self.client.get(reverse("api_teacher_me"), **auth("kharab:token:sig"))
        self.assertEqual(r.status_code, 401)

    def test_api_jawab_mein_secret_nahi(self):
        d = self.register()
        body = json.dumps(self.client.get(reverse("api_teacher_me"), **auth(d["token"])).json()).lower()
        for bad in ("pbkdf2", "hash", "gemini", "api_key", "secret"):
            self.assertNotIn(bad, body)
