"""Phase T1: teacher API ke token login ke tests. Chalane ke liye: python manage.py test quiz.tests_api_auth"""
import io
import json
import shutil
import tempfile
import time
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from . import access, views_api
from .models import Profile

PW = "Str0ng-pass-93"


def auth(token):
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


class ApiTestBase(TestCase):
    def setUp(self):
        cache.clear()           # lockout ki ginti har test mein saaf

    def post(self, name, data, **extra):
        return self.client.post(reverse(name), data=json.dumps(data), content_type="application/json", **extra)

    def register(self, username="ali", school="Al Noor School", password=PW):
        r = self.post("api_teacher_register", {"username": username, "password": password, "school_name": school})
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def make_teacher(self, admin_username, username="sana", password=PW, active=True):
        school = access.school_of(User.objects.get(username=admin_username))
        u = User.objects.create_user(username, password=password, first_name="Sana", is_active=active)
        Profile.objects.update_or_create(user=u, defaults={"school": school, "role": Profile.TEACHER})
        return u

    def login(self, username, password=PW):
        return self.post("api_teacher_login", {"username": username, "password": password})


class RegisterAndMeTests(ApiTestBase):
    def test_register_gives_token_and_me(self):
        body = self.register()
        self.assertTrue(body["ok"])
        me = body["me"]
        self.assertEqual((me["username"], me["role"], me["is_admin"]), ("ali", "admin", True))
        self.assertEqual(me["school"]["name"], "Al Noor School")
        r = self.client.get(reverse("api_teacher_me"), **auth(body["token"]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["me"]["school"]["name"], "Al Noor School")

    def test_register_without_school_name_still_makes_school(self):
        body = self.register(school="")
        self.assertTrue(body["me"]["school"]["name"])

    def test_register_weak_or_duplicate_rejected(self):
        r = self.post("api_teacher_register", {"username": "ali", "password": "123"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])
        self.assertTrue(r.json()["error"])
        self.register()
        r = self.post("api_teacher_register", {"username": "ali", "password": PW})
        self.assertEqual(r.status_code, 400)
        self.assertIn("username", r.json()["fields"])

    def test_login_ok_and_wrong(self):
        self.register()
        r = self.login("ali")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["token"])
        r = self.login("ali", "galat-password")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json(), {"ok": False, "error": views_api.MSG_BAD_LOGIN})

    def test_teacher_me_shows_teacher_role_and_school(self):
        self.register()
        self.make_teacher("ali")
        body = self.login("sana").json()
        self.assertEqual(body["me"]["role"], "teacher")
        self.assertFalse(body["me"]["is_admin"])
        self.assertEqual(body["me"]["school"]["name"], "Al Noor School")

    def test_logout_ok(self):
        token = self.register()["token"]
        r = self.client.post(reverse("api_teacher_logout"), **auth(token))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])


class TokenSafetyTests(ApiTestBase):
    def test_missing_bad_and_tampered_token(self):
        token = self.register()["token"]
        for header in ({}, auth("rubbish"), auth(token[:-2] + "xx"), {"HTTP_AUTHORIZATION": f"Token {token}"}):
            r = self.client.get(reverse("api_teacher_me"), **header)
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.json()["ok"], False)
            self.assertTrue(r.json()["error"])

    def test_session_login_does_not_open_api(self):
        self.register()
        self.client.login(username="ali", password=PW)
        self.assertEqual(self.client.get(reverse("api_teacher_me")).status_code, 401)

    def test_expired_token(self):
        self.register()
        user = User.objects.get(username="ali")
        with mock.patch("time.time", return_value=time.time() - (views_api.TOKEN_DAYS + 1) * 86400):
            old = views_api.make_token(user)
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(old)).status_code, 401)

    def test_password_change_kills_old_token(self):
        token = self.register()["token"]
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(token)).status_code, 200)
        user = User.objects.get(username="ali")
        user.set_password("Another-pass-71")
        user.save()
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(token)).status_code, 401)
        new = self.login("ali", "Another-pass-71").json()["token"]
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(new)).status_code, 200)

    def test_wrong_method_gives_json_405(self):
        r = self.client.get(reverse("api_teacher_login"))
        self.assertEqual(r.status_code, 405)
        self.assertFalse(r.json()["ok"])

    def test_bad_json_gives_400(self):
        r = self.client.post(reverse("api_teacher_login"), data="{not json", content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_form_encoded_login_also_works(self):
        self.register()
        r = self.client.post(reverse("api_teacher_login"), {"username": "ali", "password": PW})
        self.assertEqual(r.status_code, 200)


class LockoutAndInactiveTests(ApiTestBase):
    def test_five_wrong_passwords_lock(self):
        self.register()
        codes = [self.login("ali", "galat").status_code for _ in range(5)]
        self.assertEqual(codes, [401, 401, 401, 401, 429])
        r = self.login("ali", PW)                 # ab sahi password bhi nahi chalta
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.json()["error"], views_api.MSG_LOCKED)

    def test_lock_is_per_username(self):
        self.register()
        for _ in range(5):
            self.login("ali", "galat")
        self.register("bilal", "B School")          # dusre username par asar nahi
        self.assertEqual(self.login("bilal").status_code, 200)

    def test_success_resets_fail_count(self):
        self.register()
        for _ in range(4):
            self.login("ali", "galat")
        self.assertEqual(self.login("ali").status_code, 200)
        self.assertEqual(self.login("ali", "galat").status_code, 401)   # ginti dobara 1 se

    def test_deactivated_teacher_gets_clear_message(self):
        self.register()
        self.make_teacher("ali", active=False)
        r = self.login("sana")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"], views_api.MSG_INACTIVE)

    def test_deactivated_with_wrong_password_is_generic(self):
        self.register()
        self.make_teacher("ali", active=False)
        r = self.login("sana", "galat")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"], views_api.MSG_BAD_LOGIN)

    def test_token_stops_working_when_deactivated(self):
        self.register()
        t = self.make_teacher("ali")
        token = self.login("sana").json()["token"]
        t.is_active = False
        t.save()
        r = self.client.get(reverse("api_teacher_me"), **auth(token))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"], views_api.MSG_INACTIVE)


class SchoolIsolationTests(ApiTestBase):
    def test_each_token_sees_only_own_school(self):
        a = self.register("ali", "School A")["token"]
        b = self.register("bilal", "School B")["token"]
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(a)).json()["me"]["school"]["name"], "School A")
        self.assertEqual(self.client.get(reverse("api_teacher_me"), **auth(b)).json()["me"]["school"]["name"], "School B")

    def test_logo_only_own_school(self):
        from PIL import Image
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with override_settings(MEDIA_ROOT=tmp):
            a = self.register("ali", "School A")["token"]
            b = self.register("bilal", "School B")["token"]
            buf = io.BytesIO()
            Image.new("RGB", (4, 4), "red").save(buf, "PNG")
            school_a = access.school_of(User.objects.get(username="ali"))
            school_a.logo.save("a.png", ContentFile(buf.getvalue()), save=True)

            me_a = self.client.get(reverse("api_teacher_me"), **auth(a)).json()["me"]["school"]
            self.assertTrue(me_a["has_logo"])
            r = self.client.get(reverse("api_teacher_logo"), **auth(a))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "image/png")
            self.assertTrue(b"".join(r.streaming_content).startswith(b"\x89PNG"))

            me_b = self.client.get(reverse("api_teacher_me"), **auth(b)).json()["me"]["school"]
            self.assertFalse(me_b["has_logo"])
            rb = self.client.get(reverse("api_teacher_logo"), **auth(b))     # B ko A ka logo nahi milta
            self.assertEqual(rb.status_code, 404)
            self.assertFalse(rb.json()["ok"])


class DecoratorTests(ApiTestBase):
    """T2+ ke views isi decorator par chalenge: admin=True par teacher ko 403."""

    def setUp(self):
        super().setUp()
        self.rf = RequestFactory()

        @views_api.teacher_api("GET", admin=True)
        def admin_only(request):
            return views_api._ok(school=request.school.name, admin=request.is_school_admin)

        self.view = admin_only

    def test_admin_ok_teacher_403(self):
        admin_token = self.register()["token"]
        self.make_teacher("ali")
        teacher_token = self.login("sana").json()["token"]

        r = self.view(self.rf.get("/x", **auth(admin_token)))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(r.content)["school"], "Al Noor School")

        r = self.view(self.rf.get("/x", **auth(teacher_token)))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(json.loads(r.content), {"ok": False, "error": views_api.MSG_ADMIN_ONLY})

    def test_unexpected_error_becomes_clean_500_without_details(self):
        @views_api.teacher_api("GET")
        def boom(request):
            raise RuntimeError("secret-detail-123")

        token = self.register()["token"]
        with self.assertLogs("quiz.views_api", level="ERROR"):
            r = boom(self.rf.get("/x", **auth(token)))
        self.assertEqual(r.status_code, 500)
        self.assertNotIn(b"secret-detail-123", r.content)


class WebSiteStillWorksTests(ApiTestBase):
    def test_web_login_page_and_session_login_unchanged(self):
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        User.objects.create_user("webuser", password=PW)
        r = self.client.post(reverse("login"), {"username": "webuser", "password": PW})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
