"""Phase T5: chapters API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_chapters"""
import json
from unittest import mock

from django.test import Client
from django.urls import reverse

from .models import Book, Chapter, Question, Subject
from .tests_api_auth import PW, auth
from .tests_api_library import LibraryBase


class ChapterBase(LibraryBase):
    def setUp(self):
        super().setUp()
        sub = Subject.objects.create(owner=self.ali, name="Bio")
        self.book = Book.objects.create(owner=self.ali, subject=sub, title="Biology", file="books/x.pdf", page_count=20)
        self.url = reverse("api_teacher_chapters", args=[self.book.pk])

    def put(self, token, cid, data):
        return self.client.put(reverse("api_teacher_chapter", args=[self.book.pk, cid]),
                               data=json.dumps(data), content_type="application/json", **auth(token))

    def add(self, token, title, start, end):
        return self.client.post(self.url, data=json.dumps({"title": title, "start_page": start, "end_page": end}),
                                content_type="application/json", **auth(token))

    def ch(self, title, start, end, order=0):
        return Chapter.objects.create(book=self.book, title=title, start_page=start, end_page=end, order=order)

    def titles(self):
        return [(c.title, c.start_page, c.end_page, c.order) for c in self.book.chapters.all()]


class ListTests(ChapterBase):
    def test_list_for_admin_and_teacher(self):
        self.ch("One", 1, 5, 1)
        self.ch("Two", 6, 10, 2)
        for token in (self.a, self.t):                       # teacher bhi dekh sakta hai
            r = self.client.get(self.url, **auth(token))
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual([c["title"] for c in body["chapters"]], ["One", "Two"])
            self.assertEqual(body["chapters"][0]["page_count"], 5)
            self.assertEqual(body["book"]["page_count"], 20)

    def test_other_school_gets_404(self):
        r = self.client.get(self.url, **auth(self.b))
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.json()["ok"])

    def test_requires_token(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)


class AddEditDeleteTests(ChapterBase):
    def test_add_ok_and_visible_on_web(self):
        r = self.add(self.a, "Cells", 1, 6)
        self.assertEqual(r.status_code, 201)
        self.assertEqual([c["title"] for c in r.json()["chapters"]], ["Cells"])
        web = Client()
        web.login(username="ali", password=PW)
        self.assertContains(web.get(reverse("book_chapters", args=[self.book.pk])), "Cells")

    def test_add_renumbers_by_start_page(self):
        self.add(self.a, "Later", 10, 12)
        self.add(self.a, "Earlier", 1, 3)
        self.assertEqual([(t, o) for t, _, _, o in self.titles()], [("Earlier", 1), ("Later", 2)])

    def test_add_rejections(self):
        self.ch("One", 1, 5, 1)
        cases = [
            (("X", 5, 8), "pehle se"),                  # overlap
            (("X", 9, 8), "bara nahi"),                 # start > end
            (("X", 0, 3), "darmiyan"),                  # page 0
            (("X", 18, 25), "darmiyan"),                # total (20) se bahar
            (("", 6, 8), "naam"),                       # naam khali
            (("X", "abc", 8), "Page numbers"),
            (("X", None, 8), "Page numbers"),
        ]
        for (title, s, e), expect in cases:
            r = self.add(self.a, title, s, e)
            self.assertEqual(r.status_code, 400, (title, s, e))
            self.assertIn(expect, r.json()["error"])
        self.assertEqual(self.book.chapters.count(), 1)

    def test_overlap_message_names_the_clash(self):
        self.ch("Atoms", 1, 5, 1)
        r = self.add(self.a, "X", 3, 4)
        self.assertIn("Atoms", r.json()["error"])

    def test_teacher_cannot_change_chapters(self):
        c = self.ch("One", 1, 5, 1)
        self.assertEqual(self.add(self.t, "X", 6, 7).status_code, 403)
        self.assertEqual(self.put(self.t, c.pk, {"title": "Y", "start_page": 1, "end_page": 5}).status_code, 403)
        r = self.client.delete(reverse("api_teacher_chapter", args=[self.book.pk, c.pk]), **auth(self.t))
        self.assertEqual(r.status_code, 403)
        self.assertIn("school admin", r.json()["error"])
        self.assertEqual(self.titles(), [("One", 1, 5, 1)])

    def test_other_school_admin_cannot_change(self):
        c = self.ch("One", 1, 5, 1)
        self.assertEqual(self.add(self.b, "X", 6, 7).status_code, 404)
        self.assertEqual(self.put(self.b, c.pk, {"title": "Y", "start_page": 1, "end_page": 5}).status_code, 404)
        r = self.client.delete(reverse("api_teacher_chapter", args=[self.book.pk, c.pk]), **auth(self.b))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.titles(), [("One", 1, 5, 1)])

    def test_edit_ok_keeps_own_range_and_reorders(self):
        a = self.ch("A", 1, 5, 1)
        self.ch("B", 6, 10, 2)
        r = self.put(self.a, a.pk, {"title": "A renamed", "start_page": 1, "end_page": 5})   # apni hi range: overlap nahi
        self.assertEqual(r.status_code, 200)
        r = self.put(self.a, a.pk, {"title": "A moved", "start_page": 11, "end_page": 15})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([(t, o) for t, _, _, o in self.titles()], [("B", 1), ("A moved", 2)])

    def test_edit_overlap_with_other_rejected(self):
        a = self.ch("A", 1, 5, 1)
        self.ch("B", 6, 10, 2)
        r = self.put(self.a, a.pk, {"title": "A", "start_page": 4, "end_page": 7})
        self.assertEqual(r.status_code, 400)
        self.assertIn("B", r.json()["error"])
        self.assertEqual(Chapter.objects.get(pk=a.pk).end_page, 5)

    def test_edit_unknown_chapter_404(self):
        self.assertEqual(self.put(self.a, 99999, {"title": "Y", "start_page": 1, "end_page": 2}).status_code, 404)

    def test_delete_renumbers(self):
        a, b = self.ch("A", 1, 5, 1), self.ch("B", 6, 10, 2)
        r = self.client.delete(reverse("api_teacher_chapter", args=[self.book.pk, a.pk]), **auth(self.a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.titles(), [("B", 6, 10, 1)])

    def test_delete_keeps_questions(self):
        a = self.ch("A", 1, 5, 1)
        q = Question.objects.create(owner=self.ali, subject=self.book.subject, text="q", book=self.book, chapter=a)
        self.client.delete(reverse("api_teacher_chapter", args=[self.book.pk, a.pk]), **auth(self.a))
        q.refresh_from_db()
        self.assertIsNone(q.chapter)


class DetectTests(ChapterBase):
    URL = "quiz.services.detect_chapters"

    def detect(self, token, data=None):
        return self.client.post(reverse("api_teacher_chapters_detect", args=[self.book.pk]),
                                data=json.dumps(data or {}), content_type="application/json", **auth(token))

    def test_preview_only_does_not_save(self):
        self.ch("Old", 1, 3, 1)
        found = [{"title": "Ch1", "start": 1, "end": 9}, {"title": "Ch2", "start": 10, "end": 20}]
        with mock.patch(self.URL, return_value=(found, "outline")) as m:
            r = self.detect(self.a, {"first_page": 3})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["source"], "outline")
        self.assertEqual(body["chapters"][1], {"title": "Ch2", "start_page": 10, "end_page": 20})
        self.assertIn("bookmarks", body["message"])
        self.assertEqual(m.call_args[0][1], 3)
        self.assertEqual(self.titles(), [("Old", 1, 3, 1)])          # kuch badla nahi

    def test_toc_message_and_first_page_clamped(self):
        with mock.patch(self.URL, return_value=([{"title": "A", "start": 1, "end": 20}], "toc")) as m:
            r = self.detect(self.a, {"first_page": 999})
        self.assertIn("fehrist", r.json()["message"])
        self.assertEqual(m.call_args[0][1], 20)                       # page_count par rok diya
        with mock.patch(self.URL, return_value=([], "")) as m:
            self.detect(self.a, {"first_page": "abc"})
        self.assertEqual(m.call_args[0][1], 1)

    def test_nothing_found_is_clear_not_error(self):
        with mock.patch(self.URL, return_value=([], "")):
            r = self.detect(self.a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["chapters"], [])
        self.assertIn("nahi mile", r.json()["message"])

    def test_teacher_403_other_school_404(self):
        with mock.patch(self.URL, return_value=([], "")) as m:
            self.assertEqual(self.detect(self.t).status_code, 403)
            self.assertEqual(self.detect(self.b).status_code, 404)
        m.assert_not_called()                                           # AI ka kaam shuru hi nahi hua


class ReplaceTests(ChapterBase):
    def replace(self, token, chapters):
        return self.client.post(reverse("api_teacher_chapters_replace", args=[self.book.pk]),
                                data=json.dumps({"chapters": chapters}), content_type="application/json", **auth(token))

    def test_replace_all_sorted_and_numbered(self):
        self.ch("Old", 1, 3, 1)
        r = self.replace(self.a, [{"title": "Second", "start_page": 10, "end_page": 20},
                                  {"title": "First", "start_page": 1, "end_page": 9}])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.titles(), [("First", 1, 9, 1), ("Second", 10, 20, 2)])
        self.assertEqual([c["title"] for c in r.json()["chapters"]], ["First", "Second"])

    def test_replace_unlinks_questions_but_keeps_them(self):
        old = self.ch("Old", 1, 3, 1)
        q = Question.objects.create(owner=self.ali, subject=self.book.subject, text="q", book=self.book, chapter=old)
        self.replace(self.a, [{"title": "New", "start_page": 1, "end_page": 5}])
        q.refresh_from_db()
        self.assertIsNone(q.chapter)

    def test_bad_lists_change_nothing(self):
        self.ch("Keep", 1, 3, 1)
        bad = [
            ([], "Kam az kam"),
            ("nope", "Kam az kam"),
            ([{"title": "A", "start_page": 1, "end_page": 5}, {"title": "B", "start_page": 5, "end_page": 8}], "takra"),
            ([{"title": "A", "start_page": 1, "end_page": 25}], "darmiyan"),
            ([{"title": "A", "start_page": 0, "end_page": 4}], "darmiyan"),
            ([{"title": "A", "start_page": 9, "end_page": 4}], "bara nahi"),
            ([{"title": " ", "start_page": 1, "end_page": 4}], "naam"),
            ([{"title": "A", "start_page": "x", "end_page": 4}], "page numbers"),
            (["text"], "theek nahi"),
        ]
        for payload, expect in bad:
            r = self.replace(self.a, payload)
            self.assertEqual(r.status_code, 400, payload)
            self.assertIn(expect, r.json()["error"], payload)
        self.assertEqual(self.titles(), [("Keep", 1, 3, 1)])

    def test_too_many_chapters(self):
        many = [{"title": f"C{i}", "start_page": 1, "end_page": 1} for i in range(301)]
        self.assertEqual(self.replace(self.a, many).status_code, 400)

    def test_teacher_403_other_school_404(self):
        ok = [{"title": "A", "start_page": 1, "end_page": 2}]
        self.assertEqual(self.replace(self.t, ok).status_code, 403)
        self.assertEqual(self.replace(self.b, ok).status_code, 404)
        self.assertEqual(self.book.chapters.count(), 0)

    def test_book_detail_counts_new_chapters(self):
        self.replace(self.a, [{"title": "A", "start_page": 1, "end_page": 2}, {"title": "B", "start_page": 3, "end_page": 4}])
        d = self.client.get(reverse("api_teacher_book", args=[self.book.pk]), **auth(self.a)).json()["book"]
        self.assertEqual(d["n_chapters"], 2)
