"""Step 20: referral ke tests. Chalane ke liye: python manage.py test quiz.tests_referral"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import access, billing, referral
from .models import Plan, Referral, Subscription
from .tests_api_auth import auth

User = get_user_model()


def make_school(name):
    u = User.objects.create_user(name, password="pw-12345-xyz")
    return u, access.school_of(u)


def pay(school, code="basic", amount=None):
    """Asal payment jaisi subscription (admin ne lagayi, rakam > 0)."""
    return billing.assign_plan(school, Plan.objects.get(code=code), source=Subscription.SRC_PAYMENT, amount=amount)


class Codes(TestCase):
    def test_code_is_made_once_and_stable(self):
        _, s = make_school("a")
        c1 = referral.code_for(s)
        self.assertEqual(len(c1), referral.CODE_LEN)
        s.refresh_from_db()
        self.assertEqual(referral.code_for(s), c1)

    def test_codes_are_unique_and_normalized(self):
        _, a = make_school("a")
        _, b = make_school("b")
        self.assertNotEqual(referral.code_for(a), referral.code_for(b))
        c = referral.code_for(a)
        self.assertEqual(referral.school_by_code(f" {c[:4].lower()}-{c[4:].lower()} "), a)
        self.assertIsNone(referral.school_by_code("ZZZZZZZZ"))
        self.assertIsNone(referral.school_by_code(""))


class Attach(TestCase):
    def test_attach_links_new_school(self):
        _, ref = make_school("ref")
        _, new = make_school("new")
        r = referral.attach(new, referral.code_for(ref), ip="1.2.3.4")
        self.assertEqual((r.referrer, r.referred, r.status), (ref, new, Referral.PENDING))

    def test_blank_code_is_ignored(self):
        _, new = make_school("new")
        self.assertIsNone(referral.attach(new, "  "))
        self.assertEqual(Referral.objects.count(), 0)

    def test_bad_code_and_self_referral_rejected(self):
        _, new = make_school("new")
        with self.assertRaises(ValueError):
            referral.attach(new, "NOSUCHCD")
        with self.assertRaises(ValueError):
            referral.attach(new, referral.code_for(new))

    def test_school_can_only_be_referred_once(self):
        _, r1 = make_school("r1")
        _, r2 = make_school("r2")
        _, new = make_school("new")
        referral.attach(new, referral.code_for(r1))
        with self.assertRaises(ValueError):
            referral.attach(new, referral.code_for(r2))


class Reward(TestCase):
    def setUp(self):
        _, self.ref = make_school("ref")
        _, self.new = make_school("new")
        self.r = referral.attach(self.new, referral.code_for(self.ref))

    def test_free_referrer_gets_paid_plan_for_30_days(self):
        pay(self.new, "basic")
        self.r.refresh_from_db()
        self.assertEqual((self.r.status, self.r.reward_days), (Referral.REWARDED, 30))
        sub = billing.current_subscription(self.ref)
        self.assertEqual((sub.plan.code, sub.source, sub.amount_pkr), ("basic", Subscription.SRC_REFERRAL, 0))
        self.assertAlmostEqual((sub.expires - timezone.now()).days, 30, delta=1)

    def test_paying_referrer_gets_current_plan_extended(self):
        pay(self.ref, "pro")
        before = billing.current_subscription(self.ref).expires
        pay(self.new, "basic")
        sub = billing.current_subscription(self.ref)
        self.assertEqual(sub.plan.code, "pro")
        self.assertEqual(sub.expires - before, timedelta(days=30))

    def test_reward_only_once_on_first_payment(self):
        pay(self.new, "basic")
        pay(self.new, "pro")
        self.assertEqual(Subscription.objects.filter(school=self.ref, source=Subscription.SRC_REFERRAL).count(), 1)

    def test_trial_zero_amount_and_referral_subs_do_not_count(self):
        billing.assign_plan(self.new, Plan.objects.get(code="basic"), source=Subscription.SRC_TRIAL)
        billing.assign_plan(self.new, Plan.objects.get(code="basic"), source=Subscription.SRC_ADMIN, amount=0)
        self.r.refresh_from_db()
        self.assertEqual(self.r.status, Referral.PENDING)
        self.assertEqual(billing.plan_for(self.ref).code, "free")

    def test_revenue_not_counted_for_reward_sub(self):
        pay(self.new, "basic")
        paid = Subscription.objects.filter(amount_pkr__gt=0).values_list("school_id", flat=True)
        self.assertNotIn(self.ref.pk, paid)

    @override_settings(REFERRAL_MAX_REWARDS=1)
    def test_reward_cap(self):
        _, other = make_school("other")
        r2 = referral.attach(other, referral.code_for(self.ref))
        pay(self.new, "basic")
        pay(other, "basic")
        r2.refresh_from_db()
        self.assertEqual(r2.status, Referral.SKIPPED)

    @override_settings(REFERRAL_REWARD_DAYS=0)
    def test_reward_switched_off(self):
        pay(self.new, "basic")
        self.r.refresh_from_db()
        self.assertEqual(self.r.status, Referral.SKIPPED)
        self.assertEqual(billing.plan_for(self.ref).code, "free")

    def test_school_without_referral_is_unaffected(self):
        _, lone = make_school("lone")
        pay(lone, "basic")
        self.assertEqual(Subscription.objects.filter(source=Subscription.SRC_REFERRAL).count(), 0)


class Signup(TestCase):
    def setUp(self):
        cache.clear()
        _, self.ref = make_school("ref")
        self.code = referral.code_for(self.ref)

    def post(self, user, code):
        return self.client.post(reverse("signup"), {"username": user, "password1": "Sx-93-longpass-q", "password2": "Sx-93-longpass-q",
                                                    "referral_code": code})

    def test_signup_with_code_creates_referral(self):
        resp = self.post("newbie", self.code.lower())
        self.assertEqual(resp.status_code, 302)
        new = access.school_of(User.objects.get(username="newbie"))
        self.assertEqual(Referral.objects.get(referred=new).referrer, self.ref)

    def test_signup_without_code_works(self):
        self.assertEqual(self.post("newbie", "").status_code, 302)
        self.assertEqual(Referral.objects.count(), 0)

    def test_signup_with_bad_code_shows_error_and_makes_no_user(self):
        resp = self.post("newbie", "BADBADBA")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_ref_link_prefills_code(self):
        resp = self.client.get(reverse("signup") + "?ref=" + self.code)
        self.assertContains(resp, self.code)


class Pages(TestCase):
    def test_referral_page_for_admin_only(self):
        admin_u, school = make_school("boss")
        code = referral.code_for(school)             # page se pehle code banao (warna purani in-memory school naya code likh deti)
        self.client.force_login(admin_u)
        resp = self.client.get(reverse("referral"))
        self.assertContains(resp, code)
        self.assertContains(resp, "?ref=" + code)
        teacher = User.objects.create_user("t1", password="pw-12345-xyz")
        prof = access.ensure_profile(teacher)
        prof.school, prof.role = school, "teacher"
        prof.save()
        self.client.force_login(teacher)
        self.assertEqual(self.client.get(reverse("referral")).status_code, 403)

    def test_referral_page_lists_referred_schools(self):
        admin_u, school = make_school("boss")
        _, new = make_school("newschool")
        referral.attach(new, referral.code_for(school))
        pay(new, "basic")
        self.client.force_login(admin_u)
        resp = self.client.get(reverse("referral"))
        self.assertContains(resp, "newschool school")
        self.assertContains(resp, "+30 din")


class Api(TestCase):
    def setUp(self):
        cache.clear()

    def register(self, username, code=""):
        return self.client.post(reverse("api_teacher_register"),
                                {"username": username, "password": "Sx-93-longpass-q", "school_name": username + " School",
                                 "referral_code": code}, content_type="application/json")

    def test_register_with_code_and_referral_endpoint(self):
        r1 = self.register("founder")
        self.assertEqual(r1.status_code, 201)
        token1 = r1.json()["token"]
        info = self.client.get(reverse("api_teacher_referral"), **auth(token1)).json()
        self.assertTrue(info["ok"])
        self.assertEqual((info["invited"], info["paid"]), (0, 0))
        self.assertIn("?ref=" + info["code"], info["link"])

        r2 = self.register("friend", info["code"])
        self.assertEqual(r2.status_code, 201)
        info = self.client.get(reverse("api_teacher_referral"), **auth(token1)).json()
        self.assertEqual((info["invited"], info["pending"]), (1, 1))
        self.assertEqual(info["referrals"][0]["school"], "friend School")

    def test_register_with_bad_code_rejected(self):
        resp = self.register("friend", "BADBADBA")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(User.objects.filter(username="friend").exists())

    def test_referral_endpoint_needs_token(self):
        self.assertEqual(self.client.get(reverse("api_teacher_referral")).status_code, 401)
