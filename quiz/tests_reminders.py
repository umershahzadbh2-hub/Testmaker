"""Step 21: plan expiry ki yaad dehani ke tests. Chalane ke liye: python manage.py test quiz.tests_reminders"""
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import access, billing, referral, reminders
from .models import Notification, Plan, Subscription
from .tests_api_auth import auth

User = get_user_model()


def make_school(name, email=""):
    u = User.objects.create_user(name, password="pw-12345-xyz", email=email)
    return u, access.school_of(u)


def sub_expiring(school, in_days, code="basic", **kw):
    """Chalti paid subscription jo `in_days` din mein khatam hogi."""
    s = billing.assign_plan(school, Plan.objects.get(code=code), source=Subscription.SRC_ADMIN, amount=0)
    s.expires = timezone.now() + timedelta(days=in_days)
    for k, v in kw.items():
        setattr(s, k, v)
    s.save()
    return s


class Due(TestCase):
    def test_default_is_seven_days(self):
        self.assertEqual(reminders.reminder_days(), 7)

    def test_only_plans_inside_window_are_due(self):
        _, a = make_school("a")
        _, b = make_school("b")
        _, c = make_school("c")
        sa = sub_expiring(a, 6.5)
        sub_expiring(b, 9)
        sub_expiring(c, 30)
        self.assertEqual([s.pk for s in reminders.due_subscriptions()], [sa.pk])

    def test_free_plan_and_expired_not_due(self):
        _, a = make_school("a")       # free: koi subscription nahi
        _, b = make_school("b")
        sub_expiring(b, -1)           # khatam ho chuka
        self.assertEqual(reminders.due_subscriptions(), [])

    def test_trial_is_included(self):
        _, a = make_school("a")
        s = billing.assign_plan(a, Plan.objects.get(code="basic"), days=5, source=Subscription.SRC_TRIAL)
        self.assertEqual([x.pk for x in reminders.due_subscriptions()], [s.pk])

    @override_settings(REMINDER_DAYS=0)
    def test_switched_off(self):
        _, a = make_school("a")
        sub_expiring(a, 2)
        self.assertEqual(reminders.due_subscriptions(), [])

    def test_custom_days_argument(self):
        _, a = make_school("a")
        s = sub_expiring(a, 10)
        self.assertEqual(reminders.due_subscriptions(), [])
        self.assertEqual([x.pk for x in reminders.due_subscriptions(days=14)], [s.pk])


class Sending(TestCase):
    def setUp(self):
        cache.clear()
        self.admin, self.school = make_school("boss", email="boss@example.com")

    def test_sends_in_app_and_email_once(self):
        sub = sub_expiring(self.school, 3)
        res = reminders.run()
        self.assertEqual((res["due"], res["sent"], res["email"]), (1, 1, 1))
        note = Notification.objects.get(school=self.school)
        self.assertIn("Basic", note.title)
        self.assertEqual(note.url, reverse("plan"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["boss@example.com"])
        sub.refresh_from_db()
        self.assertEqual(sub.reminder_sent_for, sub.expires)

    def test_second_run_sends_nothing_new(self):
        sub_expiring(self.school, 3)
        reminders.run()
        again = reminders.run()
        self.assertEqual((again["due"], again["sent"]), (0, 0))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_claim_blocks_duplicate_even_if_list_was_stale(self):
        sub = sub_expiring(self.school, 3)
        stale = reminders.due_subscriptions()[0]
        self.assertIsNotNone(reminders.send_one(stale))
        self.assertIsNone(reminders.send_one(stale))          # doosra command wahi purani list le kar aaya
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(sub.pk, stale.pk)

    def test_extended_plan_is_reminded_again_near_new_expiry(self):
        sub = sub_expiring(self.school, 3)
        reminders.run()
        sub.refresh_from_db()
        sub.expires = timezone.now() + timedelta(days=30)     # renew/barha di gayi
        sub.save()
        self.assertEqual(reminders.run()["due"], 0)
        sub.expires = timezone.now() + timedelta(days=2)      # ab phir qareeb aa gayi
        sub.save()
        self.assertEqual(reminders.run()["sent"], 1)

    def test_no_email_address_still_gets_in_app(self):
        u, school = make_school("noemail")
        sub_expiring(school, 2)
        res = reminders.run()
        self.assertEqual((res["sent"], res["email"]), (1, 0))
        self.assertEqual(Notification.objects.filter(school=school).count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_email_failure_does_not_stop_others(self):
        sub_expiring(self.school, 2)
        with mock.patch("quiz.reminders.send_mail", side_effect=OSError("smtp down")):
            res = reminders.run()
        self.assertEqual((res["sent"], res["email"]), (1, 0))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(reminders.run()["due"], 0)           # in-app ja chuki, dobara nahi

    def test_teachers_do_not_get_email_only_admins(self):
        t = User.objects.create_user("teach", password="pw-12345-xyz", email="t@example.com")
        prof = access.ensure_profile(t)
        prof.school, prof.role = self.school, "teacher"
        prof.save()
        sub_expiring(self.school, 2)
        reminders.run()
        self.assertEqual(mail.outbox[0].to, ["boss@example.com"])

    def test_push_goes_to_admin(self):
        sub_expiring(self.school, 2)
        with mock.patch("quiz.reminders.teacher_push.notify_teacher", return_value={"sent": 1}) as m:
            res = reminders.run()
        self.assertEqual(res["push"], 1)
        self.assertEqual(m.call_args.args[0], self.admin)

    def test_dry_run_changes_nothing(self):
        sub = sub_expiring(self.school, 2)
        res = reminders.run(dry_run=True)
        self.assertEqual((res["due"], res["sent"]), (1, 0))
        sub.refresh_from_db()
        self.assertIsNone(sub.reminder_sent_for)
        self.assertEqual(Notification.objects.count(), 0)

    @override_settings(SITE_URL="https://tests.example.com")
    def test_email_has_full_renew_link(self):
        sub_expiring(self.school, 2)
        reminders.run()
        self.assertIn("https://tests.example.com/plan/", mail.outbox[0].body)

    def test_message_says_days_left(self):
        sub = sub_expiring(self.school, 3)
        title, body = reminders.message_for(sub)
        self.assertIn("3 din", title)
        sub.expires = timezone.now() + timedelta(hours=5)
        self.assertIn("1 din", reminders.message_for(sub)[0])


class Command(TestCase):
    def test_command_runs_and_is_idempotent(self):
        _, school = make_school("boss", email="b@example.com")
        sub_expiring(school, 2)
        out = StringIO()
        call_command("send_expiry_reminders", stdout=out)
        self.assertIn("1 ko yaad dehani gayi", out.getvalue())
        out2 = StringIO()
        call_command("send_expiry_reminders", stdout=out2)
        self.assertIn("0 ko yaad dehani gayi", out2.getvalue())

    def test_command_dry_run(self):
        _, school = make_school("boss")
        sub_expiring(school, 2)
        out = StringIO()
        call_command("send_expiry_reminders", "--dry-run", stdout=out)
        self.assertIn("[dry-run]", out.getvalue())
        self.assertEqual(Notification.objects.count(), 0)


class Banner(TestCase):
    def setUp(self):
        cache.clear()
        self.admin, self.school = make_school("boss")
        sub_expiring(self.school, 2)
        reminders.run()

    def test_admin_sees_banner_and_can_dismiss(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("dashboard"))
        self.assertContains(resp, "Renew karein")
        note = Notification.objects.get(school=self.school)
        resp = self.client.post(reverse("notice_read", args=[note.pk]), {"next": reverse("plan")})
        self.assertRedirects(resp, reverse("plan"))
        note.refresh_from_db()
        self.assertIsNotNone(note.read_at)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Renew karein")

    def test_teacher_does_not_see_banner(self):
        t = User.objects.create_user("teach", password="pw-12345-xyz")
        prof = access.ensure_profile(t)
        prof.school, prof.role = self.school, "teacher"
        prof.save()
        self.client.force_login(t)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Renew karein")

    def test_other_school_cannot_dismiss(self):
        other, _ = make_school("rival")
        note = Notification.objects.get(school=self.school)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("notice_read", args=[note.pk])).status_code, 404)

    def test_open_redirect_blocked(self):
        self.client.force_login(self.admin)
        note = Notification.objects.get(school=self.school)
        resp = self.client.post(reverse("notice_read", args=[note.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(resp, reverse("dashboard"))

    def test_renewing_clears_banner(self):
        billing.assign_plan(self.school, Plan.objects.get(code="pro"), source=Subscription.SRC_PAYMENT)
        self.assertEqual(Notification.objects.filter(school=self.school, read_at__isnull=True).count(), 0)

    def test_referral_extension_clears_banner(self):
        _, new = make_school("newschool")
        referral.attach(new, referral.code_for(self.school))
        billing.assign_plan(new, Plan.objects.get(code="basic"), source=Subscription.SRC_PAYMENT)
        self.assertEqual(Notification.objects.filter(school=self.school, read_at__isnull=True).count(), 0)


class Api(TestCase):
    def setUp(self):
        cache.clear()

    def register(self, username, email=""):
        r = self.client.post(reverse("api_teacher_register"),
                             {"username": username, "password": "Sx-93-longpass-q", "school_name": username + " School",
                              "email": email}, content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["token"]

    def test_register_saves_email_and_notifications_flow(self):
        token = self.register("founder", "f@example.com")
        user = User.objects.get(username="founder")
        self.assertEqual(user.email, "f@example.com")
        sub_expiring(access.school_of(user), 2)
        reminders.run()
        self.assertEqual(len(mail.outbox), 1)
        data = self.client.get(reverse("api_teacher_notifications"), **auth(token)).json()
        self.assertEqual(data["count"], 1)
        nid = data["notifications"][0]["id"]
        done = self.client.post(reverse("api_teacher_notification_read", args=[nid]), **auth(token)).json()
        self.assertTrue(done["notification"]["read"])
        self.assertEqual(self.client.get(reverse("api_teacher_notifications"), **auth(token)).json()["count"], 0)

    def test_register_with_bad_email_rejected(self):
        r = self.client.post(reverse("api_teacher_register"),
                             {"username": "x1", "password": "Sx-93-longpass-q", "email": "not-an-email"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_other_school_notification_is_404(self):
        t1 = self.register("one")
        t2 = self.register("two")
        sub_expiring(access.school_of(User.objects.get(username="one")), 2)
        reminders.run()
        nid = self.client.get(reverse("api_teacher_notifications"), **auth(t1)).json()["notifications"][0]["id"]
        r = self.client.post(reverse("api_teacher_notification_read", args=[nid]), **auth(t2))
        self.assertEqual(r.status_code, 404)


class ProfileEmail(TestCase):
    def test_profile_form_saves_email(self):
        u, school = make_school("boss")
        self.client.force_login(u)
        resp = self.client.post(reverse("profile"), {"first_name": "Boss", "email": "new@example.com",
                                                     "name": school.name, "address": "", "phone": ""})
        self.assertEqual(resp.status_code, 302)
        u.refresh_from_db()
        self.assertEqual(u.email, "new@example.com")
