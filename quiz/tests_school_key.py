"""Har school ki apni Gemini key ke tests. Chalane ke liye: python manage.py test quiz.tests_school_key

Asal AI kabhi nahi bulaya jata: urllib mock hota hai."""
import json
from unittest import mock

from django.test import TestCase, override_settings

from . import aiusage, secrets_box, services
from . import tests as web_tests
from .logfilters import redact
from .models import School
from .tests_aiusage import FakeHTTP, gemini_reply

KEY_A = "AIzaSyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
KEY_B = "AIzaSyBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"


class BoxTests(TestCase):
    def test_roundtrip_and_not_plain(self):
        tok = secrets_box.encrypt(KEY_A)
        self.assertTrue(tok.startswith("enc1:"))
        self.assertNotIn(KEY_A, tok)
        self.assertEqual(secrets_box.decrypt(tok), KEY_A)

    def test_bad_data_gives_empty(self):
        self.assertEqual(secrets_box.decrypt("enc1:garbage"), "")
        self.assertEqual(secrets_box.decrypt("plain"), "")
        self.assertEqual(secrets_box.decrypt(""), "")
        self.assertEqual(secrets_box.encrypt("  "), "")

    def test_changed_secret_cannot_decrypt(self):
        tok = secrets_box.encrypt(KEY_A)
        with override_settings(FIELD_ENCRYPTION_KEY="kuch-aur"):
            self.assertEqual(secrets_box.decrypt(tok), "")

    def test_mask(self):
        self.assertEqual(secrets_box.mask(KEY_A), "AIza…AAAA")
        self.assertNotIn(KEY_A, secrets_box.mask(KEY_A))


@override_settings(GEMINI_API_KEY="GLOBALKEY123456", GEMINI_MODEL="gem-x", AI_PROVIDER="gemini")
class SchoolKeyTests(web_tests.SchoolBase):
    def used_key(self, school_id):
        """_call_ai chalao aur dekho Gemini ko kaun si key bheji gayi."""
        sent = {}

        def fake_urlopen(req, timeout=None):
            sent["key"] = req.get_header("X-goog-api-key")
            return FakeHTTP(gemini_reply())
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with aiusage.context(school_id=school_id):
                services._call_ai(("text", "abc"), "ask")
        return sent["key"]

    def test_model_stores_encrypted(self):
        self.school.gemini_api_key = KEY_A
        self.school.save()
        raw = School.objects.get(pk=self.school.pk).gemini_key_enc
        self.assertNotIn(KEY_A, raw)
        self.assertEqual(School.objects.get(pk=self.school.pk).gemini_api_key, KEY_A)
        self.assertTrue(self.school.has_own_gemini_key)

    def test_school_without_key_uses_global(self):
        self.assertEqual(self.used_key(self.school.pk), "GLOBALKEY123456")
        self.assertEqual(self.used_key(None), "GLOBALKEY123456")

    def test_each_school_uses_its_own_key(self):
        other = School.objects.create(name="Dusra School")
        self.school.gemini_api_key = KEY_A
        self.school.save()
        other.gemini_api_key = KEY_B
        other.save()
        self.assertEqual(self.used_key(self.school.pk), KEY_A)
        self.assertEqual(self.used_key(other.pk), KEY_B)

    def test_clearing_key_falls_back_to_global(self):
        self.school.gemini_api_key = KEY_A
        self.school.save()
        self.school.gemini_api_key = ""
        self.school.save()
        self.assertEqual(self.used_key(self.school.pk), "GLOBALKEY123456")

    @override_settings(AI_PROVIDER="anthropic", GEMINI_API_KEY="")
    def test_own_key_works_even_without_global_gemini(self):
        self.school.gemini_api_key = KEY_A
        self.school.save()
        self.assertEqual(self.used_key(self.school.pk), KEY_A)

    def test_rejected_key_message_mentions_school_key(self):
        import urllib.error
        self.school.gemini_api_key = KEY_A
        self.school.save()
        err = urllib.error.HTTPError("u", 403, "forbidden", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with aiusage.context(school_id=self.school.pk):
                with self.assertRaises(services.AIError) as cm:
                    services._call_ai(("text", "abc"), "ask")
        self.assertIn("school ki apni", str(cm.exception))
        self.assertFalse(cm.exception.retryable)

    def test_usage_still_recorded_for_school(self):
        from .models import AIUsage
        self.school.gemini_api_key = KEY_A
        self.school.save()
        self.used_key(self.school.pk)
        self.assertEqual(AIUsage.objects.get().school_id, self.school.pk)

    def test_key_is_redacted_from_logs(self):
        self.school.gemini_api_key = "custom-format-key-1234567890"
        self.assertIn("***", redact("error with custom-format-key-1234567890 here"))
        self.assertNotIn("custom-format-key-1234567890", redact("error with custom-format-key-1234567890 here"))
