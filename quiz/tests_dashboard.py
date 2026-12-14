"""Step 32: admin dashboard ke tests. Chalane ke liye: python manage.py test quiz.tests_dashboard"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import access, billing, dashboard
from .models import AIUsage, GenerationJob, Paper, Plan, Profile, Question, Subscription, Subject, Book

User = get_user_model()


class Base(TestCase):
    def setUp(self):
        self.boss = User.objects.create_user("boss", password="x", is_staff=True)
        self.ali = User.objects.create_user("ali", password="x")
        self.bob = User.objects.create_user("bob", password="x")
        self.s_ali = access.school_of(self.ali)
        self.s_bob = access.school_of(self.bob)
        access.school_of(self.boss)
        self.sana = User.objects.create_user("sana", password="x")
        Profile.objects.update_or_create(user=self.sana, defaults={"school": self.s_ali, "role": Profile.TEACHER})
        self.sub = Subject.objects.create(owner=self.ali, name="Bio")
        self.book = Book.objects.create(owner=self.ali, subject=self.sub, title="B", file="books/x.pdf", page_count=5)


class AccessTests(Base):
    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("ops_dashboard")).status_code, 302)

    def test_non_staff_forbidden(self):
        self.client.login(username="ali", password="x")
        self.assertEqual(self.client.get(reverse("ops_dashboard")).status_code, 403)

    def test_staff_sees_page_and_nav_link(self):
        self.client.login(username="boss", password="x")
        r = self.client.get(reverse("ops_dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Admin dashboard")
        self.assertContains(r, reverse("ops_dashboard"))                 # nav mein link

    def test_nav_link_hidden_for_normal_user(self):
        self.client.login(username="ali", password="x")
        self.assertNotContains(self.client.get(reverse("dashboard")), "📈 Admin")


class UserStatsTests(Base):
    def test_counts(self):
        st = dashboard.user_stats()
        self.assertEqual(st["users"], 4)
        self.assertEqual(st["teachers"], 1)
        self.assertEqual(st["schools"], 3)           # ali, bob, boss
        self.assertEqual(st["new_users_month"], 4)

    def test_inactive_account_counted_separately(self):
        User.objects.filter(pk=self.bob.pk).update(is_active=False)
        st = dashboard.user_stats()
        self.assertEqual((st["users"], st["users_active_account"]), (4, 3))

    def test_active_users_30d(self):
        GenerationJob.objects.create(owner=self.ali, book=self.book)
        Paper.objects.create(owner=self.sana, subject=self.sub, title="P")
        old = GenerationJob.objects.create(owner=self.bob, book=self.book)
        GenerationJob.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=40))
        self.assertEqual(dashboard.user_stats()["active_users_30d"], 2)


@override_settings(USD_TO_PKR=300)
class UsageStatsTests(Base):
    def test_usage(self):
        j1 = GenerationJob.objects.create(owner=self.ali, book=self.book, status=GenerationJob.DONE)
        GenerationJob.objects.create(owner=self.ali, book=self.book, status=GenerationJob.FAILED)
        Question.objects.create(owner=self.ali, subject=self.sub, text="q", generation=j1)
        Question.objects.create(owner=self.ali, subject=self.sub, text="manual")          # AI se nahi
        Paper.objects.create(owner=self.ali, subject=self.sub, title="P")
        AIUsage.objects.create(school=self.s_ali, provider="gemini", input_tokens=100, output_tokens=50, cost_usd=Decimal("0.01"))
        AIUsage.objects.create(school=self.s_bob, provider="gemini", input_tokens=10, output_tokens=10, cost_usd=Decimal("0.05"))
        st = dashboard.usage_stats()
        self.assertEqual((st["jobs_month"], st["jobs_done"], st["jobs_failed"]), (2, 1, 1))
        self.assertEqual((st["questions_month"], st["papers_month"]), (1, 1))
        self.assertEqual(st["ai"]["calls"], 2)
        self.assertEqual(st["ai"]["cost_pkr"], Decimal("18.00"))
        self.assertEqual(st["top_schools"][0]["school_id"], self.s_bob.pk)              # sab se mehnga pehle


class RevenueTests(Base):
    def test_assign_plan_records_amount(self):
        basic, pro = Plan.objects.get(code="basic"), Plan.objects.get(code="pro")
        self.assertEqual(billing.assign_plan(self.s_ali, basic).amount_pkr, 1500)
        self.assertEqual(billing.assign_plan(self.s_ali, pro, source=Subscription.SRC_TRIAL).amount_pkr, 0)
        self.assertEqual(billing.assign_plan(self.s_ali, basic, amount=1000).amount_pkr, 1000)

    def test_revenue_and_mrr(self):
        billing.assign_plan(self.s_ali, Plan.objects.get(code="basic"))                   # 1500
        billing.assign_plan(self.s_bob, Plan.objects.get(code="pro"), source=Subscription.SRC_TRIAL)   # trial: 0
        st = dashboard.revenue_stats()
        self.assertEqual((st["month_revenue"], st["total_revenue"]), (1500, 1500))
        self.assertEqual(st["mrr"], 1500 + 4000)                    # trial ki Pro bhi chalti paid plan hai (qeemat 4000)
        self.assertEqual(st["paying_schools"], 2)
        plans = dict(st["plans"])
        self.assertEqual((plans["Basic"], plans["Pro"], plans["Free"]), (1, 1, 1))        # boss ka school Free par

    def test_months_and_margin(self):
        sub = billing.assign_plan(self.s_ali, Plan.objects.get(code="basic"))
        Subscription.objects.filter(pk=sub.pk).update(created=timezone.now() - timedelta(days=70))
        billing.assign_plan(self.s_bob, Plan.objects.get(code="basic"))
        st = dashboard.revenue_stats()
        self.assertEqual(st["month_revenue"], 1500)
        self.assertEqual(st["total_revenue"], 3000)
        self.assertEqual(sum(m["revenue"] for m in st["months"]), 3000)
        self.assertEqual(st["margin_pkr"], Decimal(1500) - st["ai_cost_pkr"])

    def test_expired_subscription_not_in_mrr(self):
        sub = billing.assign_plan(self.s_ali, Plan.objects.get(code="basic"), days=5)
        Subscription.objects.filter(pk=sub.pk).update(expires=timezone.now() - timedelta(minutes=1))
        st = dashboard.revenue_stats()
        self.assertEqual((st["mrr"], st["paying_schools"]), (0, 0))
        self.assertEqual(st["total_revenue"], 1500)                  # wasooli purani bhi gini jati hai

    def test_expiring_soon_list(self):
        billing.assign_plan(self.s_ali, Plan.objects.get(code="basic"), days=3)
        billing.assign_plan(self.s_bob, Plan.objects.get(code="basic"), days=20)
        soon = dashboard.revenue_stats()["expiring_soon"]
        self.assertEqual([r["school"] for r in soon], [self.s_ali.name])

    def test_page_renders_with_data(self):
        billing.assign_plan(self.s_ali, Plan.objects.get(code="basic"))
        self.client.login(username="boss", password="x")
        r = self.client.get(reverse("ops_dashboard"))
        self.assertContains(r, "Rs. 1500")
        self.assertContains(r, "Basic")


class WizardTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.u = User.objects.create_user("wiz", password="x")
        self.client.login(username="wiz", password="x")

    def _steps(self):
        from . import onboarding
        return {s["key"]: s for s in onboarding.steps(self.u)}

    def test_new_user_sees_subject_step_first(self):
        s = self._steps()
        self.assertTrue(s["subject"]["current"])
        self.assertTrue(s["book"]["locked"])
        r = self.client.get("/")
        self.assertContains(r, "Shuru karein")
        self.assertContains(r, "0/5")

    def test_progress_moves_on(self):
        from .models import Subject
        Subject.objects.create(owner=self.u, name="English")
        s = self._steps()
        self.assertTrue(s["subject"]["done"])
        self.assertTrue(s["book"]["current"])
        self.assertContains(self.client.get("/"), "1/5")
