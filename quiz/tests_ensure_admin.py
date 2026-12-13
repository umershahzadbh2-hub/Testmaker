import os
from io import StringIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase

from quiz.models import Profile


def run(**env):
    out = StringIO()
    with mock.patch.dict(os.environ, env, clear=False):
        call_command("ensure_admin", stdout=out)
    return out.getvalue()


class EnsureAdminTests(TestCase):
    def test_skips_without_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ADMIN_USERNAME", None)
            os.environ.pop("ADMIN_PASSWORD", None)
            out = StringIO()
            call_command("ensure_admin", stdout=out)
        self.assertEqual(get_user_model().objects.count(), 0)

    def test_creates_admin_and_school(self):
        run(ADMIN_USERNAME="boss", ADMIN_PASSWORD="pw-12345-xyz", ADMIN_SCHOOL_NAME="Demo School")
        u = get_user_model().objects.get(username="boss")
        self.assertTrue(u.is_superuser and u.is_staff and u.check_password("pw-12345-xyz"))
        self.assertEqual(u.profile.role, Profile.ADMIN)
        self.assertEqual(u.profile.school.name, "Demo School")

    def test_second_run_syncs_password_no_duplicate(self):
        run(ADMIN_USERNAME="boss", ADMIN_PASSWORD="old-pass-1234")
        run(ADMIN_USERNAME="boss", ADMIN_PASSWORD="new-pass-5678")
        self.assertEqual(get_user_model().objects.filter(username="boss").count(), 1)
        self.assertTrue(get_user_model().objects.get(username="boss").check_password("new-pass-5678"))

    def test_password_not_printed(self):
        out = run(ADMIN_USERNAME="boss", ADMIN_PASSWORD="secret-value-999")
        self.assertNotIn("secret-value-999", out)
