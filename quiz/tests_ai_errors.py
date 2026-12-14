"""AI key/limit ke paigham ke tests. Chalane ke liye: python manage.py test quiz.tests_ai_errors"""
from unittest import mock

from django.test import override_settings

from . import services
from .models import GenerationJob
from .tests_api_jobs import START, JobBase

NO_KEYS = dict(AI_KEY_PRECHECK=True, AI_PROVIDER="gemini", GEMINI_API_KEY="", ANTHROPIC_API_KEY="")


class AiErrorTests(JobBase):
    @override_settings(**NO_KEYS)
    def test_no_key_means_no_job(self):
        with mock.patch(START) as m:
            r = self.gen(self.a)
        self.assertEqual((r.status_code, r.json()["code"]), (503, "no_ai_key"))
        self.assertIn("Django admin", r.json()["error"])
        self.assertFalse(GenerationJob.objects.exists())
        m.assert_not_called()

    def test_kinds(self):
        for status, detail, kind in ((401, "", "bad_key"), (400, "API key not valid", "bad_key"),
                                     (429, "slow down", "rate"), (429, "RequestsPerDay", "quota"),
                                     (404, "", "model"), (503, "", "server"), (400, "too big", "request")):
            self.assertEqual(services._http_kind(status, detail), kind, (status, detail))

    def test_advice_depends_on_role(self):
        err = services.ai_error("bad_key")
        self.assertIn("Django admin", services.explain(err, self.ali))
