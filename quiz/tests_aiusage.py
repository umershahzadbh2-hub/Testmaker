"""Step 31: AI token aur kharcha tracking ke tests. Chalane ke liye: python manage.py test quiz.tests_aiusage

Asal AI kabhi nahi bulaya jata: urllib / anthropic mock hote hain."""
import json
import sys
import types
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from . import access, aiusage, services
from . import tests as web_tests
from . import tests_api_jobs as api_jobs
from .models import AIUsage, GenerationJob
from .tests_api_auth import auth

PRICES = {"gemini": (1.0, 2.0), "anthropic": (3.0, 15.0)}


class FakeHTTP:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def gemini_reply(prompt=1000, out=500, thoughts=0):
    return {"candidates": [{"content": {"parts": [{"text": "[]"}]}}],
            "usageMetadata": {"promptTokenCount": prompt, "candidatesTokenCount": out, "thoughtsTokenCount": thoughts}}


@override_settings(AI_PRICES=PRICES, USD_TO_PKR=300, GEMINI_API_KEY="k", GEMINI_MODEL="gem-x")
class RecordTests(web_tests.SchoolBase):
    def call_gemini(self, **kw):
        with mock.patch("urllib.request.urlopen", return_value=FakeHTTP(gemini_reply(**kw))):
            return services._call_gemini(("text", "abc"), "ask")

    def test_cost_math(self):
        self.assertEqual(aiusage.cost_usd("gemini", 1000, 500), Decimal("0.002000"))
        self.assertEqual(aiusage.cost_usd("anthropic", 1_000_000, 1_000_000), Decimal("18.000000"))
        self.assertEqual(aiusage.cost_usd("unknown", 5, 5), Decimal("0.000000"))
        self.assertEqual(aiusage.to_pkr(Decimal("0.002")), Decimal("0.60"))

    def test_no_tokens_no_row(self):
        self.assertIsNone(aiusage.record("gemini", "m", 0, 0))
        self.assertEqual(AIUsage.objects.count(), 0)

    def test_gemini_call_records_in_context(self):
        with aiusage.context(school_id=self.school.pk, user_id=self.admin.pk, job_id=self.job.pk, kind="generate"):
            self.assertEqual(self.call_gemini(prompt=1000, out=400, thoughts=100), "[]")
        u = AIUsage.objects.get()
        self.assertEqual((u.school_id, u.user_id, u.job_id, u.kind), (self.school.pk, self.admin.pk, self.job.pk, "generate"))
        self.assertEqual((u.provider, u.model, u.input_tokens, u.output_tokens), ("gemini", "gem-x", 1000, 500))
        self.assertEqual(u.cost_usd, Decimal("0.002000"))

    def test_call_without_context_still_recorded_without_school(self):
        self.call_gemini()
        u = AIUsage.objects.get()
        self.assertIsNone(u.school_id)

    def test_context_is_restored(self):
        with aiusage.context(school_id=1):
            with aiusage.context(school_id=2):
                self.assertEqual(aiusage._local.ctx["school_id"], 2)
            self.assertEqual(aiusage._local.ctx["school_id"], 1)
        self.assertIsNone(aiusage._local.ctx)

    @override_settings(ANTHROPIC_API_KEY="k", ANTHROPIC_MODEL="claude-x")
    def test_anthropic_call_records(self):
        msg = types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="hello")],
                                    usage=types.SimpleNamespace(input_tokens=2000, output_tokens=1000))
        fake = types.ModuleType("anthropic")
        fake.Anthropic = lambda **kw: types.SimpleNamespace(messages=types.SimpleNamespace(create=lambda **k: msg))
        with mock.patch.dict(sys.modules, {"anthropic": fake}):
            with aiusage.context(school_id=self.school.pk):
                self.assertEqual(services._call_anthropic(("text", "abc"), "ask"), "hello")
        u = AIUsage.objects.get()
        self.assertEqual((u.provider, u.input_tokens, u.output_tokens), ("anthropic", 2000, 1000))
        self.assertEqual(u.cost_usd, Decimal("0.021000"))

    def test_record_never_breaks_the_call(self):
        with mock.patch.object(AIUsage.objects, "create", side_effect=RuntimeError("db band")):
            self.assertIsNone(aiusage.record("gemini", "m", 10, 10))
            self.assertEqual(self.call_gemini(), "[]")           # AI ka jawab phir bhi aata hai

    def test_run_generation_sets_school_and_job(self):
        seen = {}
        with mock.patch("quiz.services._run_generation", side_effect=lambda jid: seen.update(aiusage._local.ctx)):
            services.run_generation(self.job.pk)
        self.assertEqual((seen["school_id"], seen["user_id"], seen["job_id"], seen["kind"]),
                         (self.school.pk, self.admin.pk, self.job.pk, "generate"))

    def test_regenerate_sets_context(self):
        seen = {}
        with mock.patch("quiz.services._regenerate_question", side_effect=lambda q: seen.update(aiusage._local.ctx)):
            services.regenerate_question(self.q)
        self.assertEqual((seen["school_id"], seen["user_id"], seen["kind"]), (self.school.pk, self.admin.pk, "regenerate"))


@override_settings(AI_PRICES=PRICES, USD_TO_PKR=300)
class ReportTests(web_tests.SchoolBase):
    def setUp(self):
        super().setUp()
        AIUsage.objects.create(school=self.school, user=self.admin, job=self.job, provider="gemini", model="m",
                               input_tokens=1000, output_tokens=500, cost_usd=Decimal("0.002"))
        AIUsage.objects.create(school=self.school, user=self.teacher, provider="gemini", model="m",
                               input_tokens=3000, output_tokens=1000, cost_usd=Decimal("0.005"))
        AIUsage.objects.create(school=access.school_of(self.other), user=self.other, provider="gemini", model="m",
                               input_tokens=9000, output_tokens=9000, cost_usd=Decimal("1.0"))

    def test_summary_is_per_school(self):
        t = aiusage.summary(self.school)
        self.assertEqual((t["calls"], t["input_tokens"], t["output_tokens"], t["total_tokens"]), (2, 4000, 1500, 5500))
        self.assertEqual(t["cost_usd"], Decimal("0.007"))
        self.assertEqual(t["cost_pkr"], Decimal("2.10"))

    def test_job_summary(self):
        self.assertEqual(aiusage.job_summary(self.job)["calls"], 1)

    def test_by_user_sorted_by_cost(self):
        rows = aiusage.by_user(self.school)
        self.assertEqual([r["username"] for r in rows], ["teach_a", "admin_a"])
        self.assertEqual(rows[0]["tokens"], 4000)

    def test_by_month_current_first(self):
        months = aiusage.by_month(self.school, 3)
        self.assertEqual(len(months), 3)
        self.assertEqual(months[0]["calls"], 2)
        self.assertEqual(months[1]["calls"], 0)

    def test_month_start_offsets(self):
        self.assertLess(aiusage.month_start(-1), aiusage.month_start())
        self.assertEqual(aiusage.month_start(-12).month, aiusage.month_start().month)
        self.assertEqual(aiusage.month_start(1).day, 1)

    def test_platform_by_school(self):
        rows = aiusage.platform_by_school()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["cost_usd"], Decimal("1.0"))            # sab se mehnga pehle

    def test_usage_page_admin_only(self):
        r = self.client.get(reverse("usage"))
        self.assertContains(r, "Rs. 2.10")
        self.assertContains(r, "teach_a")
        self.assertNotContains(r, "9000")                                  # doosre school ka data nahi
        self.as_user("teach_a")
        self.assertEqual(self.client.get(reverse("usage")).status_code, 403)

    def test_job_page_shows_cost(self):
        r = self.client.get(reverse("job_detail", args=[self.job.pk]))
        self.assertContains(r, "AI: 1 call")
        self.assertContains(r, "1500 tokens")


@override_settings(AI_PRICES=PRICES, USD_TO_PKR=300)
class ApiUsageTests(api_jobs.JobBase):
    def test_admin_gets_usage_teacher_forbidden(self):
        AIUsage.objects.create(school=self.ali.profile.school, user=self.ali, provider="gemini", model="m",
                               input_tokens=100, output_tokens=50, cost_usd=Decimal("0.5"))
        r = self.client.get(reverse("api_teacher_usage"), **auth(self.a))
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual((d["month"]["calls"], d["month"]["total_tokens"], d["month"]["cost_usd"], d["month"]["cost_pkr"]),
                         (1, 150, 0.5, 150.0))
        self.assertEqual(d["users"][0]["username"], "ali")
        self.assertEqual(len(d["months"]), 6)
        self.assertEqual(self.client.get(reverse("api_teacher_usage"), **auth(self.t)).status_code, 403)
        self.assertEqual(self.client.get(reverse("api_teacher_usage")).status_code, 401)
