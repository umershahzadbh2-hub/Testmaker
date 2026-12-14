"""Book Library Step 8: teacher app library API.
Chalane ke liye: python manage.py test quiz.tests_api_app_library"""
from .models import Book, Subject
from .tests_api_library import LibraryBase, pdf_bytes


class AppLibraryTests(LibraryBase):
    def setUp(self):
        super().setUp()
        self.sub = Subject.objects.create(owner=self.ali, name="Bio")
        self.school = self.book(self.ali, "School", subject=self.sub, class_name="9")
        self.glob = self.book(self.bilal, "Global", scope=Book.GLOBAL, subject_name="bio", class_name="10")

    def book(self, owner, title, **kw):
        return Book.objects.create(owner=owner, title=title, file="books/x.pdf", page_count=5, **kw)

    def rows(self, token, **params):
        r = self.get("api_teacher_books", token, **params)
        self.assertEqual(r.status_code, 200, r.content)
        return {b["title"]: b for b in r.json()["books"]}

    def test_teacher_upload_list_and_flags(self):
        new = self.upload_ok(token=self.t, subject=self.sub.pk, title="Meri")
        self.assertEqual((new["scope"], new["source"], new["can_edit"], new["can_delete"]),
                         ("personal", "pdf", True, True))
        rows = self.rows(self.t)
        self.assertEqual(set(rows), {"School", "Global", "Meri"})
        self.assertFalse(rows["School"]["can_delete"])
        self.assertFalse(rows["Global"]["can_edit"])
        admin = self.rows(self.a)
        self.assertTrue(admin["Meri"]["can_delete"])
        self.assertTrue(admin["School"]["can_edit"])
        self.assertFalse(admin["Global"]["can_delete"])
        self.assertNotIn("Meri", self.rows(self.b))

    def test_tabs_and_filters(self):
        self.upload_ok(token=self.t, subject=self.sub.pk, title="Meri")
        self.assertEqual(set(self.rows(self.t, scope="school")), {"School"})
        self.assertEqual(set(self.rows(self.t, scope="global")), {"Global"})
        self.assertEqual(set(self.rows(self.t, scope="personal")), {"Meri"})
        self.assertEqual(set(self.rows(self.t, subject_name="BIO")), {"School", "Global", "Meri"})
        self.assertEqual(set(self.rows(self.t, **{"class": "10"})), {"Global"})
        d = self.get("api_teacher_books", self.t, scope="global").json()
        self.assertEqual(d["filters"], {"classes": ["10"], "subjects": ["bio"]})
        self.assertEqual(d["tab_counts"], {"global": 1, "school": 1, "personal": 1})
        self.assertEqual(self.get("api_teacher_books", self.t, scope="x").status_code, 400)

    def test_teacher_delete_only_own(self):
        new = self.upload_ok(token=self.t, subject=self.sub.pk, title="Meri")
        for book in (self.school, self.glob):
            self.assertEqual(self.delete("api_teacher_book", self.t, [book.pk]).status_code, 403)
        self.assertEqual(self.delete("api_teacher_book", self.t, [new["id"]]).status_code, 200)
        self.assertEqual(Book.objects.count(), 2)

    def test_teacher_bad_file_rejected(self):
        r = self.upload(self.t, pdf_bytes(), self.sub.pk, name="b.txt")
        self.assertEqual(r.status_code, 400, r.content)
