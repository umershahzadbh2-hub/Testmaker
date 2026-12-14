"""Saaf error paigham ke tests. Chalane ke liye: python manage.py test quiz.tests_errors"""
from unittest import mock

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.urls import reverse

from . import errors, services
from .models import GenerationJob
from .tests_api_auth import auth
from .tests_api_jobs import JobBase


class PageTests(SimpleTestCase):
    def test_error_pages_say_what_to_do(self):
        for name in ("404.html", "403.html", "403_csrf.html", "500.html"):
            self.assertIn("Ab kya karein", render_to_string(name), name)


class MessageTests(JobBase):
    def test_crash_hides_technical_name(self):
        job = self.job(status=GenerationJob.RUNNING, params={})
        with mock.patch("quiz.services._run", side_effect=KeyError("secret-detail")):
            services.run_generation(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.message, errors.JOB_CRASH)

    def test_api_404_is_not_django_english(self):
        r = self.client.get(reverse("api_teacher_job", args=[999999]), **auth(self.a))
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("matches the given query", r.json()["error"])
