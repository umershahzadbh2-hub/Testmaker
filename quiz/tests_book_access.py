"""Book Library Step 2: access rules. Chalane ke liye: python manage.py test quiz.tests_book_access"""
import json
from unittest import mock

from django.test import Client
from django.urls import reverse

from . import access, aiusage, billing, services
from .models import Book, Chapter, Question, Subject
from .tests_api_auth import PW, auth
from .tests_api_library import LibraryBase


class AccessBase(LibraryBase):
    def setUp(self):
        super().setUp()
        sa = Subject.objects.create(owner=self.ali, name="Bio")
        sb = Subject.objects.create(owner=self.bilal, name="Bio")
        self.school_a = self.book(self.ali, "A school", subject=sa)
        self.school_b = self.book(self.bilal, "B school", subject=sb)
        self.mine = self.book(self.sana, "Sana meri", subject=sa, scope=Book.PERSONAL)
        self.admins_own = self.book(self.ali, "Ali meri", subject=sa, scope=Book.PERSONAL)
        # platform admin School B mein hai, taake school A ke liye global book "bahar" ki ho
        self.bilal.is_staff = True
        self.bilal.save()
        self.glob = self.book(self.bilal, "Global", scope=Book.GLOBAL, subject_name="Bio")
        self.draft = self.book(self.bilal, "Global draft", scope=Book.GLOBAL, status=Book.DRAFT)

    def book(self, owner, title, **kw):
        return Book.objects.create(owner=owner, title=title, file="books/x.pdf", page_count=20, **kw)

    def web(self, username):
        c = Client()
        self.assertTrue(c.login(username=username, password=PW))
        return c

    def titles(self, user):
        user = type(user).objects.get(pk=user.pk)
        return set(access.books_for(user).values_list("title", flat=True))


class ViewRules(AccessBase):
    def test_who_sees_what(self):
        self.assertEqual(self.titles(self.sana), {"A school", "Sana meri", "Global"})
        self.assertEqual(self.titles(self.ali), {"A school", "Sana meri", "Ali meri", "Global"})
        self.assertEqual(self.titles(self.bilal), {"B school", "Global", "Global draft"})

    def test_chapters_follow_books(self):
        for b in (self.school_b, self.admins_own, self.glob):
            Chapter.objects.create(book=b, title=b.title, start_page=1, end_page=2)
        self.assertEqual(set(access.chapters_for(self.sana).values_list("title", flat=True)), {"Global"})

    def test_hidden_books_404_by_url(self):
        web = self.web("sana")
        for b in (self.school_b, self.admins_own, self.draft):
            for name in ("book_detail", "book_chapters", "book_file"):
                self.assertEqual(web.get(reverse(name, args=[b.pk])).status_code, 404, (b.title, name))
            self.assertEqual(self.get("api_teacher_book", self.t, [b.pk]).status_code, 404, b.title)
            self.assertEqual(self.get("api_teacher_chapters", self.t, [b.pk]).status_code, 404, b.title)

    def test_both_schools_open_global(self):
        for user, token in (("sana", self.t), ("ali", self.a), ("bilal", self.b)):
            self.assertEqual(self.web(user).get(reverse("book_detail", args=[self.glob.pk])).status_code, 200)
            self.assertEqual(self.get("api_teacher_book", token, [self.glob.pk]).status_code, 200)

    def test_question_count_is_per_school(self):
        for owner in (self.ali, self.bilal):
            Question.objects.create(owner=owner, subject=Subject.objects.filter(owner=owner).first(),
                                    book=self.glob, text=f"Q {owner}")
        self.assertEqual(self.get("api_teacher_book", self.a, [self.glob.pk]).json()["book"]["n_questions"], 1)


class ManageRules(AccessBase):
    def can(self, user, book):
        return access.can_manage_book(type(user).objects.get(pk=user.pk), book)

    def test_matrix(self):
        rows = [(self.sana, self.mine, True), (self.sana, self.school_a, False), (self.sana, self.glob, False),
                (self.ali, self.mine, True), (self.ali, self.school_a, True), (self.ali, self.glob, False),
                (self.bilal, self.glob, True), (self.bilal, self.school_a, False)]
        for user, book, want in rows:
            self.assertEqual(self.can(user, book), want, (user.username, book.title))

    def test_school_admin_cannot_delete_global(self):
        r = self.delete("api_teacher_book", self.a, [self.glob.pk])
        self.assertEqual(r.status_code, 403)
        web = self.web("ali")
        self.assertEqual(web.post(reverse("book_delete", args=[self.glob.pk])).status_code, 403)
        r = web.post(reverse("chapter_add", args=[self.glob.pk]), {"title": "X", "start_page": 1, "end_page": 2})
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Book.objects.filter(pk=self.glob.pk).exists())
        self.assertFalse(self.glob.chapters.exists())

    def test_teacher_manages_only_own_book(self):
        data = json.dumps({"title": "X", "start_page": 1, "end_page": 2})
        for book, code in ((self.mine, 201), (self.school_a, 403)):
            r = self.client.post(reverse("api_teacher_chapters", args=[book.pk]), data=data,
                                 content_type="application/json", **auth(self.t))
            self.assertEqual(r.status_code, code, book.title)
        web = self.web("sana")
        self.assertEqual(web.post(reverse("book_delete", args=[self.school_a.pk])).status_code, 403)
        self.assertEqual(web.post(reverse("book_delete", args=[self.mine.pk])).status_code, 302)

    def test_platform_admin_deletes_global(self):
        self.assertEqual(self.delete("api_teacher_book", self.b, [self.glob.pk]).status_code, 200)


class QuotaKeyAndLimit(AccessBase):
    def test_global_not_counted_in_max_books(self):
        self.assertEqual(billing.books_count(access.school_of(self.bilal)), 1)

    def test_detect_uses_requesters_school(self):
        seen = {}

        def fake_ai(*a, **kw):
            seen.update(aiusage.current())
            return '{"chapters": []}'

        with mock.patch.object(services, "PdfReader") as reader, \
                mock.patch.object(services, "chapters_from_outline", return_value=[]), \
                mock.patch.object(services, "_content_block", return_value=("text", "x")), \
                mock.patch.object(services, "_call_ai", side_effect=fake_ai):
            reader.return_value.pages = [None] * 20
            services.detect_chapters(self.glob, 1, self.ali)
        self.assertEqual(seen["school_id"], access.school_of(self.ali).pk)
        self.assertEqual(seen["user_id"], self.ali.pk)
