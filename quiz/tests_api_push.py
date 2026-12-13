"""Phase T11: push token API, FCM sender aur job-alert hooks ke tests.
Chalane ke liye: python manage.py test quiz.tests_api_push

Asli FCM/internet kabhi nahi chalta: _send_all / requests mock hote hain."""
import json
from io import StringIO
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from . import services, teacher_push
from .models import GenerationJob, Question, TeacherPushToken
from .tests import EngineBase, FakeAI
from .tests_api_auth import auth
from .tests_api_library import LibraryBase

TOK_A = "dKq3-fake_token_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA:APA91b_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
TOK_B = "eLr4-fake_token_BBBBBBBBBBBBBBBBBBBBBBBBBBBBBB:APA91b_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
FAKE_SA = json.dumps({"project_id": "demo-proj", "client_email": "x@demo-proj.iam.gserviceaccount.com",
                      "private_key": "-----BEGIN PRIVATE KEY-----\nSECRETSECRET\n-----END PRIVATE KEY-----\n"})
CONFIGURED = override_settings(FCM_SERVICE_ACCOUNT_JSON=FAKE_SA, TEACHER_PUSH_ASYNC=False)

try:
    import requests  # noqa: F401
    import google.oauth2.service_account  # noqa: F401
    HAVE_PKGS = True
except ImportError:
    HAVE_PKGS = False


class PushTokenApiTests(LibraryBase):
    def push(self, token_auth, token=TOK_A, device="Redmi Note", method="post"):
        body = {"token": token, "device": device}
        fn = getattr(self.client, method)
        return fn(reverse("api_teacher_push_token"), data=json.dumps(body),
                  content_type="application/json", **auth(token_auth))

    def test_register_then_refresh(self):
        r = self.push(self.t)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["registered"])
        r = self.push(self.t, device="Redmi 2")
        self.assertEqual(r.status_code, 200)
        row = TeacherPushToken.objects.get()
        self.assertEqual((row.user, row.device), (self.sana, "Redmi 2"))

    def test_needs_login(self):
        r = self.client.post(reverse("api_teacher_push_token"), data=json.dumps({"token": TOK_A}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 401)
        self.assertFalse(TeacherPushToken.objects.exists())

    def test_bad_token_rejected(self):
        for bad in ("", "short", "has space " + TOK_A, "x" * 600, None):
            r = self.push(self.t, token=bad)
            self.assertEqual(r.status_code, 400, bad)
            self.assertFalse(r.json()["ok"])
        self.assertFalse(TeacherPushToken.objects.exists())

    def test_same_phone_new_user_takes_token(self):
        self.push(self.t)
        self.push(self.a)                       # wahi phone ab ali se login
        row = TeacherPushToken.objects.get()
        self.assertEqual(row.user, self.ali)

    def test_delete_only_own_token(self):
        self.push(self.t)
        r = self.push(self.a, method="delete")             # ali sana ka token nahi hata sakta
        self.assertEqual(r.json()["removed"], 0)
        self.assertEqual(TeacherPushToken.objects.count(), 1)
        r = self.push(self.t, method="delete")
        self.assertEqual(r.json()["removed"], 1)
        self.assertFalse(TeacherPushToken.objects.exists())

    def test_logout_removes_that_device_only(self):
        self.push(self.t, TOK_A)
        self.push(self.t, TOK_B)
        r = self.client.post(reverse("api_teacher_logout"), data=json.dumps({"push_token": TOK_A}),
                             content_type="application/json", **auth(self.t))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(list(TeacherPushToken.objects.values_list("token", flat=True)), [TOK_B])

    def test_logout_without_body_or_bad_body_still_works(self):
        self.push(self.t)
        r = self.client.post(reverse("api_teacher_logout"), **auth(self.t))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("api_teacher_logout"), data="{not json", content_type="application/json",
                             **auth(self.t))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(TeacherPushToken.objects.count(), 1)       # token app ne nahi bheja: kuch nahi hata

    def test_only_latest_ten_tokens_kept(self):
        for i in range(12):
            self.assertIn(self.push(self.t, token=f"tok-{i:02d}-" + "z" * 30).status_code, (200, 201))
        self.assertEqual(TeacherPushToken.objects.filter(user=self.sana).count(), teacher_push.MAX_TOKENS_PER_USER)

    def test_deactivated_user_cannot_register(self):
        User.objects.filter(pk=self.sana.pk).update(is_active=False)
        self.assertEqual(self.push(self.t).status_code, 403)


class SenderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("u", password="x")

    def test_not_configured_is_silent_skip(self):
        with override_settings(FCM_SERVICE_ACCOUNT_JSON=""):
            res = teacher_push.notify_teacher(self.user, "t", "b")
        self.assertEqual((res["sent"], res["skipped"]), (0, "not_configured"))

    def test_broken_secret_is_silent_skip(self):
        with override_settings(FCM_SERVICE_ACCOUNT_JSON="/no/such/file.json"):
            self.assertFalse(teacher_push.is_configured())
            self.assertEqual(teacher_push.notify_teacher(self.user, "t", "b")["skipped"], "not_configured")

    @CONFIGURED
    def test_no_tokens_and_inactive_skip(self):
        self.assertEqual(teacher_push.notify_teacher(self.user, "t", "b")["skipped"], "no_tokens")
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.user.refresh_from_db()
        self.assertEqual(teacher_push.notify_teacher(self.user, "t", "b")["skipped"], "inactive")

    @CONFIGURED
    def test_sends_to_all_phones_of_user(self):
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        TeacherPushToken.objects.create(user=self.user, token=TOK_B)
        with mock.patch.object(teacher_push, "_send_all", return_value={"sent": 2}) as m:
            res = teacher_push.notify_teacher(self.user, "T", "B", {"job_id": 5})
        self.assertEqual(res["sent"], 2)
        tokens, title, body, data = m.call_args[0]
        self.assertEqual((set(tokens), title, body, data), ({TOK_A, TOK_B}, "T", "B", {"job_id": 5}))

    @CONFIGURED
    def test_notify_never_raises(self):
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        with mock.patch.object(teacher_push, "_send_all", side_effect=RuntimeError("boom")):
            res = teacher_push.notify_teacher(self.user, "T", "B")
        self.assertEqual(res["failed"], 1)

    def test_payload_shape(self):
        p = teacher_push._payload(TOK_A, "T", "B", {"job_id": 7, "screen": "review"})["message"]
        self.assertEqual(p["token"], TOK_A)
        self.assertEqual(p["data"], {"job_id": "7", "screen": "review"})        # sab string
        self.assertEqual(p["android"]["notification"]["channel_id"], "kaam_updates")
        self.assertEqual(p["android"]["priority"], "HIGH")

    @CONFIGURED
    def test_send_all_survives_missing_google_login(self):
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        with mock.patch.object(teacher_push, "_access_token", side_effect=ValueError("SECRETSECRET")):
            res = teacher_push._send_all([TOK_A], "t", "b", {})
        self.assertEqual((res["sent"], res["failed"]), (0, 1))
        self.assertNotIn("SECRETSECRET", json.dumps(res))          # error mein secret nahi
        self.assertTrue(TeacherPushToken.objects.exists())          # token nahi hata

    @CONFIGURED
    @mock.patch.object(teacher_push, "_access_token", return_value="ya29.fake")
    def test_send_all_results_and_dead_token_removed(self, _tok):
        if not HAVE_PKGS:
            self.skipTest("requests/google-auth install nahi")
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        TeacherPushToken.objects.create(user=self.user, token=TOK_B)

        def resp(code, status=""):
            r = mock.Mock(status_code=code)
            r.json.return_value = {"error": {"status": status}} if status else {}
            return r

        calls = []

        def post(url, json=None, timeout=None, headers=None):
            calls.append((url, json, headers))
            return resp(200) if json["message"]["token"] == TOK_A else resp(404, "UNREGISTERED")

        with mock.patch("requests.Session") as S:
            S.return_value.__enter__.return_value.post.side_effect = post
            res = teacher_push._send_all([TOK_A, TOK_B], "T", "B", {"a": 1})
        self.assertEqual((res["sent"], res["removed"], res["failed"]), (1, 1, 0))
        self.assertEqual(list(TeacherPushToken.objects.values_list("token", flat=True)), [TOK_A])
        self.assertIn("demo-proj/messages:send", calls[0][0])
        self.assertEqual(calls[0][2]["Authorization"], "Bearer ya29.fake")

    @CONFIGURED
    @mock.patch.object(teacher_push, "_access_token", return_value="ya29.fake")
    def test_server_error_keeps_token(self, _tok):
        if not HAVE_PKGS:
            self.skipTest("requests/google-auth install nahi")
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        bad = mock.Mock(status_code=503)
        bad.json.return_value = {"error": {"status": "UNAVAILABLE"}}
        with mock.patch("requests.Session") as S:
            S.return_value.__enter__.return_value.post.return_value = bad
            res = teacher_push._send_all([TOK_A], "T", "B", {})
        self.assertEqual((res["sent"], res["removed"], res["failed"]), (0, 0, 1))
        self.assertTrue(TeacherPushToken.objects.exists())


class JobAlertTests(EngineBase):
    """Job khatam hone par push; push ka koi bhi masla job ko nahi rokta."""

    def setUp(self):
        super().setUp()
        TeacherPushToken.objects.create(user=self.user, token=TOK_A)
        ov = override_settings(FCM_SERVICE_ACCOUNT_JSON=FAKE_SA, TEACHER_PUSH_ASYNC=False)
        ov.enable()
        self.addCleanup(ov.disable)

    def run_with_push(self, job, ai):
        with mock.patch.object(teacher_push, "_send_all", return_value={"sent": 1}) as m:
            job = self.run_job(job, ai)
        return job, m

    def test_done_push(self):
        job, m = self.run_with_push(self.job(), FakeAI())
        self.assertEqual(job.status, GenerationJob.DONE)
        m.assert_called_once()
        tokens, title, body, data = m.call_args[0]
        self.assertEqual(tokens, [TOK_A])
        self.assertIn("Sawal tayyar", title)
        self.assertIn("17 sawal", body)
        self.assertEqual((data["type"], data["job_id"], data["screen"]), ("job_done", job.pk, "review"))

    def test_failed_push(self):
        bad = FakeAI(fail_times=99, fail_exc=services.AIError("API key galat hai"))
        job, m = self.run_with_push(self.job(), bad)
        self.assertEqual(job.status, GenerationJob.FAILED)
        m.assert_called_once()
        self.assertEqual(m.call_args[0][3]["type"], "job_failed")

    def test_cancel_push(self):
        def cancel_now(n):
            if n == 1:
                GenerationJob.objects.filter(pk=jid).update(cancel_requested=True)
        job = self.job()
        jid = job.pk
        job, m = self.run_with_push(job, FakeAI(on_call=cancel_now))
        self.assertEqual(job.status, GenerationJob.CANCELLED)
        m.assert_called_once()
        self.assertEqual(m.call_args[0][3]["type"], "job_cancelled")

    def test_push_failure_never_breaks_job(self):
        with mock.patch.object(teacher_push, "notify_teacher", side_effect=RuntimeError("boom")):
            job = self.run_job(self.job(), FakeAI())
        self.assertEqual(job.status, GenerationJob.DONE, job.message)
        self.assertEqual(Question.objects.filter(generation=job).count(), 17)

    def test_wrong_secret_still_done(self):
        # secret/network kharab: _send_all ke andar masla, job phir bhi 'done'
        with mock.patch.object(teacher_push, "_access_token", side_effect=RuntimeError("no")):
            job = self.run_job(self.job(), FakeAI())
        self.assertEqual(job.status, GenerationJob.DONE)

    def test_no_secret_no_push(self):
        with override_settings(FCM_SERVICE_ACCOUNT_JSON=""), \
                mock.patch.object(teacher_push, "_send_all") as m:
            job = self.run_job(self.job(), FakeAI())
        self.assertEqual(job.status, GenerationJob.DONE)
        m.assert_not_called()


class CommandTests(TestCase):
    def test_not_configured_clear_error(self):
        with override_settings(FCM_SERVICE_ACCOUNT_JSON=""):
            with self.assertRaises(CommandError) as cm:
                call_command("test_teacher_push", "--check", stdout=StringIO())
        self.assertIn("FCM_SERVICE_ACCOUNT_JSON", str(cm.exception))

    @CONFIGURED
    def test_sends_to_users_phone(self):
        if not HAVE_PKGS:
            self.skipTest("requests/google-auth install nahi")
        u = User.objects.create_user("ali", password="x")
        TeacherPushToken.objects.create(user=u, token=TOK_A)
        out = StringIO()
        with mock.patch.object(teacher_push, "_access_token", return_value="ya29"), \
                mock.patch.object(teacher_push, "_send_all",
                                  return_value={"sent": 1, "removed": 0, "failed": 0, "errors": []}) as m:
            call_command("test_teacher_push", "ali", stdout=out)
        self.assertEqual(m.call_args[0][0], [TOK_A])
        self.assertIn("Bheji: 1", out.getvalue())

    @CONFIGURED
    def test_user_without_phone_clear_error(self):
        if not HAVE_PKGS:
            self.skipTest("requests/google-auth install nahi")
        User.objects.create_user("ali", password="x")
        with mock.patch.object(teacher_push, "_access_token", return_value="ya29"):
            with self.assertRaises(CommandError) as cm:
                call_command("test_teacher_push", "ali", stdout=StringIO())
        self.assertIn("register", str(cm.exception))
