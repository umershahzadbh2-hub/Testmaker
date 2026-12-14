from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Subject


class EmptyStateTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("empty", password="x")
        self.client.login(username="empty", password="x")

    def test_subjects_empty_has_big_button(self):
        r = self.client.get(reverse("subjects"))
        self.assertContains(r, "Pehla subject banayein")
        self.assertContains(r, "#subject-form")

    def test_books_empty_for_admin(self):
        Subject.objects.create(owner=self.u, name="English")
        r = self.client.get(reverse("book_list"))
        self.assertContains(r, "Pehli kitab upload karein")
        self.assertContains(r, 'href="#upload"')

    def test_questions_empty_and_filtered(self):
        r = self.client.get(reverse("question_list"))
        self.assertContains(r, "Abhi koi sawal nahi")
        self.assertContains(r, reverse("book_list"))
        r = self.client.get(reverse("question_list") + "?q=zzz")
        self.assertContains(r, "Filter saaf karein")
        self.assertNotContains(r, "Abhi koi sawal nahi")

    def test_papers_empty_has_create_button(self):
        r = self.client.get(reverse("paper_list"))
        self.assertContains(r, "Pehla paper banayein")
        self.assertContains(r, reverse("paper_create"))
