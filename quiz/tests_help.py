"""#22 Help/FAQ page. Chalane ke liye: python manage.py test quiz.tests_help"""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import helpfaq


class HelpPageTests(TestCase):
    def test_opens_without_login_and_shows_faq(self):
        r = self.client.get(reverse("help"))
        self.assertEqual(r.status_code, 200)
        for q, _a in helpfaq.FAQ:
            self.assertContains(r, q)
        self.assertContains(r, "Password bhool jayein")

    @override_settings(HELP_VIDEO_URL="")
    def test_no_video_card_when_url_empty(self):
        self.assertNotContains(self.client.get(reverse("help")), "Video dekhein")

    @override_settings(HELP_VIDEO_URL="https://example.com/guide")
    def test_video_link_from_settings(self):
        r = self.client.get(reverse("help"))
        self.assertContains(r, "https://example.com/guide")
        self.assertContains(r, "Video dekhein")

    def test_question_mark_link_on_pages(self):
        User.objects.create_user("h", password="x")
        self.client.login(username="h", password="x")
        self.assertContains(self.client.get(reverse("dashboard")), 'class="helpq"')

    def test_login_page_has_help_link(self):
        self.assertContains(self.client.get(reverse("login")), 'class="helpq"')

    def test_faq_covers_required_topics(self):
        text = " ".join(q for q, _ in helpfaq.FAQ).lower()
        for word in ("upload", "chapters", "kitni der", "review", "print", "password"):
            self.assertIn(word, text)
