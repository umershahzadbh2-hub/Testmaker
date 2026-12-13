"""Step 29: subscription plans aur free quota ke tests. Chalane ke liye: python manage.py test quiz.tests_billing"""
import json
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import access, billing
from . import tests as web_tests
from . import tests_api_jobs as api_jobs
from .models import GenerationJob, Plan, Profile, Subscription
from .tests_api_auth import auth

User = get_user_model()
GEN = {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3, "n_long": 2, "marks_long": 5,
       "language": "same", "difficulty": "mixed", "scope": "whole"}      # 17 sawal


class PlanBasics(TestCase):
    def test_default_plans_are_seeded(self):
        self.assertEqual(set(Plan.objects.values_list("code", flat=True)), {"free", "basic", "pro"})
        self.assertEqual(Plan.objects.filter(is_default=True).count(), 1)
        self.assertEqual(billing.default_plan().code, "free")

    def test_default_plan_recreated_if_missing(self):
        Plan.objects.all().delete()
        self.assertEqual(billing.default_plan().code, "free")
        self.assertTrue(Plan.objects.get(code="free").is_default)

    def test_school_without_subscription_gets_free(self):
        u = User.objects.create_user("solo", password="x")
        self.assertEqual(billing.plan_for(access.school_of(u)).code, "free")

    def test_assign_plan_and_expiry(self):
        u = User.objects.create_user("solo", password="x")
        school = access.school_of(u)
        pro = Plan.objects.get(code="pro")
        sub = billing.assign_plan(school, pro, days=10)
        self.assertEqual(billing.plan_for(school).code, "pro")
        self.assertTrue(sub.is_current)
        # muddat khatam: wapas Free
        Subscription.objects.filter(pk=sub.pk).update(expires=timezone.now() - timedelta(minutes=1))
        self.assertEqual(billing.plan_for(school).code, "free")

    def test_assign_plan_replaces_old_subscription(self):
        u = User.objects.create_user("solo", password="x")
        school = access.school_of(u)
        billing.assign_plan(school, Plan.objects.get(code="basic"))
        billing.assign_plan(school, Plan.objects.get(code="pro"))
        self.assertEqual(Subscription.objects.filter(school=school, status=Subscription.ACTIVE).count(), 1)
        self.assertEqual(billing.plan_for(school).code, "pro")

    def test_future_subscription_not_active_yet(self):
        u = User.objects.create_user("solo", password="x")
        school = access.school_of(u)
        Subscription.objects.create(school=school, plan=Plan.objects.get(code="pro"),
                                    starts=timezone.now() + timedelta(days=1))
        self.assertEqual(billing.plan_for(school).code, "free")


class WebQuotaTests(web_tests.SchoolBase):
    def url(self):
        return reverse("book_generate", args=[self.book.pk])

    def test_monthly_question_quota_blocks(self):
        Plan.objects.filter(code="free").update(questions_per_month=20)
        self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)            # 17 <= 20
        self.assertEqual(billing.questions_used(self.school), 17)
        n = GenerationJob.objects.count()
        r = self.client.post(self.url(), GEN)                                            # 17 > 3 baqi
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "quota kam hai")
        self.assertEqual(GenerationJob.objects.count(), n)

    def test_failed_and_cancelled_jobs_do_not_count(self):
        Plan.objects.filter(code="free").update(questions_per_month=20)
        for st in (GenerationJob.FAILED, GenerationJob.CANCELLED):
            GenerationJob.objects.create(owner=self.admin, book=self.book, status=st, params={"total_questions": 17})
        self.assertEqual(billing.questions_used(self.school), 0)
        self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)

    def test_quota_is_shared_across_school_teachers(self):
        Plan.objects.filter(code="free").update(questions_per_month=20)
        self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)
        self.as_user("teach_a")
        self.assertContains(self.client.post(self.url(), GEN), "quota kam hai")

    def test_other_school_not_counted(self):
        Plan.objects.filter(code="free").update(questions_per_month=20)
        GenerationJob.objects.create(owner=self.other, book=self.book, params={"total_questions": 500})
        self.assertEqual(billing.questions_used(self.school), 0)

    def test_unlimited_when_zero(self):
        Plan.objects.filter(code="free").update(questions_per_month=0)
        for _ in range(3):
            self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)

    def test_paid_plan_lifts_quota(self):
        Plan.objects.filter(code="free").update(questions_per_month=5)
        self.assertContains(self.client.post(self.url(), GEN), "quota kam hai")
        billing.assign_plan(self.school, Plan.objects.get(code="pro"))
        self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)

    def test_plan_jobs_per_day_overrides_settings(self):
        # setUp pehle hi ek GenerationJob bana deta hai, is liye had 2 rakhi: setUp wali (1) + pehli POST (2)
        Plan.objects.filter(code="free").update(jobs_per_day=2, questions_per_month=0)
        self.assertEqual(self.client.post(self.url(), GEN).status_code, 302)
        r = self.client.post(self.url(), GEN)
        self.assertContains(r, "Aaj ki had poori")

    def test_teacher_limit(self):
        Plan.objects.filter(code="free").update(max_teachers=2)         # teach_a pehle se hai
        ok = self.client.post(reverse("teachers"), {"username": "teach_b", "first_name": "B", "password": "Tmp-pass-9271"})
        self.assertEqual(ok.status_code, 302)
        self.assertTrue(User.objects.filter(username="teach_b").exists())
        self.client.post(reverse("teachers"), {"username": "teach_c", "first_name": "C", "password": "Tmp-pass-9271"})
        self.assertFalse(User.objects.filter(username="teach_c").exists())
        self.assertEqual(billing.teachers_count(self.school), 2)

    def test_book_limit_check(self):
        Plan.objects.filter(code="free").update(max_books=1)            # setUp mein 1 book hai
        self.assertIn("1 books", billing.check_add_book(self.school))
        Plan.objects.filter(code="free").update(max_books=0)
        self.assertIsNone(billing.check_add_book(self.school))

    def test_plan_page(self):
        r = self.client.get(reverse("plan"))
        self.assertContains(r, "Free")
        self.assertContains(r, "Basic")
        self.assertContains(r, "Pro")
        self.assertContains(r, "AI sawal")

    def test_plan_page_needs_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("plan")).status_code, 302)


class ApiQuotaTests(api_jobs.JobBase):
    def test_generate_blocked_by_monthly_quota(self):
        Plan.objects.filter(code="free").update(questions_per_month=20)
        with mock.patch(api_jobs.START, return_value=True):
            self.assertEqual(self.gen(self.a).status_code, 201)
            r = self.gen(self.a, n_mcq=11)
        self.assertEqual(r.status_code, 429)
        body = r.json()
        self.assertEqual(body["code"], "quota_exceeded")
        self.assertEqual(body["questions_left"], 3)

    def test_plan_endpoint(self):
        Plan.objects.filter(code="free").update(questions_per_month=100)
        r = self.client.get(reverse("api_teacher_plan"), **auth(self.a))
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertEqual(d["plan"]["code"], "free")
        self.assertEqual(d["limits"]["questions_per_month"], 100)
        self.assertEqual(d["questions_left"], 100)
        self.assertEqual({p["code"] for p in d["plans"]}, {"free", "basic", "pro"})

    def test_plan_endpoint_needs_token(self):
        self.assertEqual(self.client.get(reverse("api_teacher_plan")).status_code, 401)
