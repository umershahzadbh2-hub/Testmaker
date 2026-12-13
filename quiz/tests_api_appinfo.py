"""Phase T14: app-info API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_appinfo"""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse


class AppInfoTests(TestCase):
    def setUp(self):
        cache.clear()

    def get(self):
        return self.client.get(reverse("api_teacher_app_info"))

    def test_bina_token_chalti_hai(self):
        r = self.get()
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["ok"])
        self.assertIn("min_build", d["app"])
        self.assertIn("text", d["support"])

    @override_settings(TEACHER_APP_MIN_BUILD=3, TEACHER_APP_LATEST_BUILD=5, TEACHER_APP_UPDATE_URL=" https://x.example/app ",
                       TEACHER_SUPPORT_PHONE="0300-1234567", TEACHER_SUPPORT_TEXT="Subah 9 se 5 baje")
    def test_settings_ki_qimat(self):
        d = self.get().json()
        self.assertEqual(d["app"]["min_build"], 3)
        self.assertEqual(d["app"]["latest_build"], 5)
        self.assertEqual(d["app"]["update_url"], "https://x.example/app")
        self.assertEqual(d["support"]["phone"], "0300-1234567")

    @override_settings(TEACHER_APP_MIN_BUILD=4, TEACHER_APP_LATEST_BUILD=2)
    def test_latest_min_se_kam_na_ho(self):
        self.assertEqual(self.get().json()["app"]["latest_build"], 4)

    @override_settings(TEACHER_APP_MIN_BUILD="kharab")
    def test_kharab_setting_crash_nahi(self):
        r = self.get()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["app"]["min_build"], 1)

    def test_post_par_405(self):
        r = self.client.post(reverse("api_teacher_app_info"))
        self.assertEqual(r.status_code, 405)

    def test_koi_secret_nahi(self):
        body = self.get().content.decode()
        for bad in ("SECRET", "API_KEY", "password", "token"):
            self.assertNotIn(bad.lower(), body.lower())
