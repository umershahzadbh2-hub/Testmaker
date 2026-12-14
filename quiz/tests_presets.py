"""Preset (Monthly Test / Mid Term / Final Exam) ke tests. Chalane ke liye: python manage.py test quiz.tests_presets"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from . import access, presets
from .forms import GenerateForm
from .models import Book, Profile, SchoolPreset, Subject
from .tests_api_auth import ApiTestBase, auth


class PresetListTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("pr", password="x")
        self.client.login(username="pr", password="x")
        subject = Subject.objects.create(owner=self.u, name="English")
        self.book = Book.objects.create(owner=self.u, subject=subject, title="Eng 5", file="books/x.pdf", page_count=10)

    def test_names_and_totals(self):
        got = {p["key"]: (p["name"], p["total_questions"], p["total_marks"]) for p in presets.all_presets()}
        self.assertEqual(got, {"monthly": ("Monthly Test", 16, 25),
                               "midterm": ("Mid Term", 28, 50),
                               "final": ("Final Exam", 35, 75)})

    def test_every_preset_passes_generate_form(self):
        for p in presets.all_presets():
            data = {k: p[k] for k in ("n_mcq", "marks_mcq", "n_short", "marks_short", "n_long", "marks_long")}
            data.update(scope="whole", language="same", difficulty="mixed")
            form = GenerateForm(data, book=self.book)
            self.assertTrue(form.is_valid(), (p["key"], form.errors))
            self.assertEqual(form.params["total_marks"], p["total_marks"])
            self.assertEqual(form.params["total_questions"], p["total_questions"])

    def test_book_page_shows_preset_buttons(self):
        r = self.client.get(reverse("book_detail", args=[self.book.pk]))
        for name in ("Monthly Test", "Mid Term", "Final Exam"):
            self.assertContains(r, name)
        self.assertContains(r, 'data-nm="10" data-mm="1" data-ns="5" data-ms="2" data-nl="1" data-ml="5"')


class PresetApiTests(ApiTestBase):
    def test_dashboard_lists_presets(self):
        tok = self.register("preset_t", "School P")["token"]
        r = self.client.get(reverse("api_teacher_dashboard"), **auth(tok))
        got = r.json()["presets"]
        self.assertEqual([p["key"] for p in got], ["monthly", "midterm", "final"])
        self.assertEqual(got[1]["n_mcq"], 20)
        self.assertEqual(got[1]["total_marks"], 50)


class SchoolPresetTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("sp_admin", password="x")
        self.client.login(username="sp_admin", password="x")
        self.school = access.school_of(self.admin)
        self.data = {"name": "Weekly", "n_mcq": 5, "marks_mcq": 1, "n_short": 2, "marks_short": 2,
                     "n_long": 0, "marks_long": 5}

    def test_add_show_and_delete(self):
        self.client.post(reverse("preset_list"), self.data)
        last = presets.all_presets(self.school)[-1]
        self.assertEqual((last["name"], last["total_marks"]), ("Weekly", 9))
        self.client.post(reverse("preset_delete", args=[last["id"]]))
        self.assertEqual(len(presets.all_presets(self.school)), 3)

    def test_bad_values_rejected(self):
        for change in ({"name": "mid term"}, {"marks_mcq": 0}, {"n_mcq": 0, "n_short": 0}):
            self.client.post(reverse("preset_list"), {**self.data, **change})
        self.assertFalse(SchoolPreset.objects.exists())

    def test_other_school_and_teacher_blocked(self):
        other = User.objects.create_user("sp_other", password="x")
        p = SchoolPreset.objects.create(school=access.school_of(other), name="Secret", n_mcq=1)
        self.assertEqual(len(presets.all_presets(self.school)), 3)
        self.assertEqual(self.client.post(reverse("preset_delete", args=[p.pk])).status_code, 404)
        Profile.objects.filter(user=self.admin).update(role=Profile.TEACHER)
        self.assertEqual(self.client.get(reverse("preset_list")).status_code, 403)
