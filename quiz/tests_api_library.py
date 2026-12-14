"""Phase T2: dashboard, subjects, books API ke tests. Chalane ke liye: python manage.py test quiz.tests_api_library"""
import io
import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from pypdf import PdfWriter

from .models import Book, GenerationJob, Paper, Question, Subject
from .tests_api_auth import PW, ApiTestBase, auth


def pdf_bytes(pages=3, password=None):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=200, height=200)
    if password:
        w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


class LibraryBase(ApiTestBase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.mkdtemp()
        ov = override_settings(MEDIA_ROOT=tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(shutil.rmtree, tmp, True)
        self.a = self.register("ali", "School A")["token"]          # School A admin
        self.make_teacher("ali")                                     # sana: School A teacher
        self.t = self.login("sana").json()["token"]
        self.b = self.register("bilal", "School B")["token"]        # School B admin
        self.ali = User.objects.get(username="ali")
        self.sana = User.objects.get(username="sana")
        self.bilal = User.objects.get(username="bilal")

    # --- chhote madadgar
    def get(self, name, token, args=None, **params):
        return self.client.get(reverse(name, args=args), params, **auth(token))

    def delete(self, name, token, args=None):
        return self.client.delete(reverse(name, args=args), **auth(token))

    def add_subject(self, token, name="Biology"):
        r = self.post("api_teacher_subjects", {"name": name}, **auth(token))
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["subject"]["id"]

    def upload(self, token, data, subject, name="b.pdf", title="Bio"):
        f = SimpleUploadedFile(name, data, content_type="application/pdf")
        return self.client.post(reverse("api_teacher_books"),
                                {"subject": subject, "title": title, "file": f}, **auth(token))

    def upload_ok(self, token=None, subject=None, pages=3, title="Bio"):
        token = token or self.a
        subject = subject or self.add_subject(token)
        r = self.upload(token, pdf_bytes(pages), subject, title=title)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["book"]


class DashboardTests(LibraryBase):
    def seed(self):
        sub = Subject.objects.create(owner=self.ali, name="Math")
        book = Book.objects.create(owner=self.ali, subject=sub, title="M", file="books/x.pdf", page_count=9)
        for i, ok in enumerate((True, True, False)):
            Question.objects.create(owner=self.ali, subject=sub, text=f"q{i}", approved=ok, book=book)
        Question.objects.create(owner=self.sana, subject=sub, text="t1", approved=True)
        Paper.objects.create(owner=self.ali, subject=sub, title="P1")
        Paper.objects.create(owner=self.sana, subject=sub, title="P2")

    def check_same_as_web(self, username, token):
        web = Client()
        self.assertTrue(web.login(username=username, password=PW))
        ctx = web.get(reverse("dashboard")).context
        api = self.get("api_teacher_dashboard", token).json()
        self.assertEqual(
            (api["books"], api["chapters"], api["questions"], api["approved"], api["pending"], api["papers"]),
            (ctx["n_books"], ctx["n_chapters"], ctx["n_q"], ctx["n_approved"], ctx["n_pending"], ctx["n_p"]))
        return api

    def test_numbers_match_web_for_admin_and_teacher(self):
        self.seed()
        adm = self.check_same_as_web("ali", self.a)
        tch = self.check_same_as_web("sana", self.t)
        self.assertEqual((adm["papers"], tch["papers"]), (2, 1))       # teacher sirf apne papers
        self.assertEqual(adm["pending"], 1)

    def test_other_school_sees_nothing(self):
        self.seed()
        api = self.get("api_teacher_dashboard", self.b).json()
        self.assertEqual((api["books"], api["questions"], api["papers"]), (0, 0, 0))

    def test_running_jobs_and_daily_quota(self):
        self.seed()
        book = Book.objects.get(title="M")
        q = GenerationJob.objects.create(owner=self.ali, book=book, status=GenerationJob.QUEUED, message="intezar")
        # 'running' lekin server mein chal nahi rahi (restart): dashboard par failed ho kar nikal jati hai
        GenerationJob.objects.create(owner=self.ali, book=book, status=GenerationJob.RUNNING)
        GenerationJob.objects.create(owner=self.sana, book=book, status=GenerationJob.QUEUED)
        with override_settings(MAX_JOBS_PER_DAY=20):
            api = self.get("api_teacher_dashboard", self.a).json()
            self.assertEqual([j["id"] for j in api["running_jobs"] if j["id"] == q.pk], [q.pk])
            self.assertEqual(len(api["running_jobs"]), 2)               # ali ki queued + sana ki queued (admin sab dekhta hai)
            self.assertEqual(api["jobs_left"], 18)                      # ali ne aaj 2 job banayin
            teacher = self.get("api_teacher_dashboard", self.t).json()
            self.assertEqual(len(teacher["running_jobs"]), 1)           # sana sirf apni
            self.assertEqual(teacher["jobs_left"], 19)
        with override_settings(MAX_JOBS_PER_DAY=0):
            self.assertIsNone(self.get("api_teacher_dashboard", self.a).json()["jobs_left"])

    def test_requires_token(self):
        self.assertEqual(self.client.get(reverse("api_teacher_dashboard")).status_code, 401)


class SubjectTests(LibraryBase):
    def test_create_list_with_counts(self):
        sid = self.add_subject(self.t, "Physics")                      # teacher bhi bana sakta hai (web ki tarah)
        Question.objects.create(owner=self.sana, subject=Subject.objects.get(pk=sid), text="x")
        r = self.get("api_teacher_subjects", self.a).json()
        self.assertEqual([(s["name"], s["n_questions"]) for s in r["subjects"]], [("Physics", 1)])

    def test_blank_name_rejected(self):
        r = self.post("api_teacher_subjects", {"name": ""}, **auth(self.a))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_list_is_school_scoped(self):
        self.add_subject(self.a, "A-only")
        self.assertEqual(self.get("api_teacher_subjects", self.b).json()["subjects"], [])

    def test_delete_admin_only_and_school_scoped(self):
        sid = self.add_subject(self.a)
        r = self.delete("api_teacher_subject", self.t, [sid])
        self.assertEqual(r.status_code, 403)
        self.assertIn("school admin", r.json()["error"])
        self.assertEqual(self.delete("api_teacher_subject", self.b, [sid]).status_code, 404)   # dusra school
        self.assertTrue(Subject.objects.filter(pk=sid).exists())
        self.assertEqual(self.delete("api_teacher_subject", self.a, [sid]).status_code, 200)
        self.assertFalse(Subject.objects.filter(pk=sid).exists())


class BookListDetailTests(LibraryBase):
    def test_list_filter_search_and_scope(self):
        bio, chem = self.add_subject(self.a, "Bio"), self.add_subject(self.a, "Chem")
        self.upload_ok(subject=bio, title="Cell Biology")
        self.upload_ok(subject=chem, title="Atoms")
        self.upload_ok(token=self.b, title="Secret B book")
        allb = self.get("api_teacher_books", self.t).json()
        self.assertEqual(sorted(b["title"] for b in allb["books"]), ["Atoms", "Cell Biology"])
        self.assertEqual(allb["total"], 2)
        by_sub = self.get("api_teacher_books", self.a, subject=bio).json()
        self.assertEqual([b["title"] for b in by_sub["books"]], ["Cell Biology"])
        by_q = self.get("api_teacher_books", self.a, q="atom").json()
        self.assertEqual([b["title"] for b in by_q["books"]], ["Atoms"])
        self.assertEqual(self.get("api_teacher_books", self.a, subject="abc").status_code, 400)

    def test_pagination(self):
        sub = Subject.objects.create(owner=self.ali, name="S")
        for i in range(25):
            Book.objects.create(owner=self.ali, subject=sub, title=f"B{i}", file="books/x.pdf", page_count=5)
        p1 = self.get("api_teacher_books", self.a).json()
        p2 = self.get("api_teacher_books", self.a, page=2).json()
        self.assertEqual((len(p1["books"]), len(p2["books"]), p1["pages"], p1["total"]), (20, 5, 2, 25))

    def test_detail_counts_and_scope(self):
        book = self.upload_ok(pages=4)
        b = Book.objects.get(pk=book["id"])
        Question.objects.create(owner=self.ali, subject=b.subject, text="a", approved=True, book=b)
        Question.objects.create(owner=self.ali, subject=b.subject, text="p", approved=False, book=b)
        GenerationJob.objects.create(owner=self.ali, book=b, status=GenerationJob.DONE)
        d = self.get("api_teacher_book", self.a, [b.pk]).json()["book"]
        self.assertEqual((d["page_count"], d["n_questions"], d["n_chapters"], d["n_approved"], d["n_pending"]),
                         (4, 2, 0, 1, 1))
        self.assertEqual(len(d["jobs"]), 1)
        r = self.get("api_teacher_book", self.b, [b.pk])                 # dusre school ko 404
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.json()["ok"])
        self.assertEqual(self.get("api_teacher_book", self.a, [999999]).status_code, 404)


class BookUploadTests(LibraryBase):
    def test_upload_ok_visible_on_web(self):
        sid = self.add_subject(self.a)
        r = self.upload(self.a, pdf_bytes(3), sid, title="My Book")
        self.assertEqual(r.status_code, 201)
        body = r.json()["book"]
        self.assertEqual((body["title"], body["page_count"], body["n_chapters"]), ("My Book", 3, 0))
        self.assertEqual(Book.objects.get(pk=body["id"]).owner, self.ali)
        web = Client()
        web.login(username="sana", password=PW)                          # school ka teacher web par bhi dekhta hai
        self.assertContains(web.get(reverse("book_list")), "My Book")

    def test_teacher_upload_is_personal(self):
        sid = self.add_subject(self.a)
        r = self.upload(self.t, pdf_bytes(), sid)
        self.assertEqual(r.status_code, 201, r.content)
        book = Book.objects.get()
        self.assertEqual((book.owner, book.scope), (self.sana, Book.PERSONAL))

    def test_rejections_have_clear_messages(self):
        sid = self.add_subject(self.a)
        cases = [
            (dict(data=b"<html>not a pdf</html>"), "asli PDF file nahi"),
            (dict(data=pdf_bytes(), name="b.txt"), "Sirf PDF"),
            (dict(data=b"%PDF-1.4\ngarbage and no xref"), "parh nahi saka"),
            (dict(data=pdf_bytes(password="secret")), "password-protected"),
        ]
        for kw, expect in cases:
            r = self.upload(self.a, subject=sid, **kw)
            self.assertEqual(r.status_code, 400, expect)
            self.assertIn(expect, r.json()["error"])
        with override_settings(MAX_UPLOAD_PDF_MB=0.0001):
            r = self.upload(self.a, pdf_bytes(5), sid)
        self.assertEqual(r.status_code, 400)
        self.assertIn("bohat bari", r.json()["error"])
        self.assertEqual(Book.objects.count(), 0)

    def test_missing_file_or_title_rejected(self):
        sid = self.add_subject(self.a)
        r = self.client.post(reverse("api_teacher_books"), {"subject": sid, "title": "x"}, **auth(self.a))
        self.assertEqual(r.status_code, 400)
        self.assertIn("file", r.json()["fields"])

    def test_subject_of_other_school_rejected(self):
        other = self.add_subject(self.b, "B subject")
        r = self.upload(self.a, pdf_bytes(), other)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Book.objects.count(), 0)


class BookFileAndDeleteTests(LibraryBase):
    def setUp(self):
        super().setUp()
        self.data = pdf_bytes(6)
        sid = self.add_subject(self.a)
        r = self.upload(self.a, self.data, sid)
        self.book_id = r.json()["book"]["id"]

    def file(self, token, **extra):
        return self.client.get(reverse("api_teacher_book_file", args=[self.book_id]), **auth(token), **extra)

    def test_full_download_for_teacher_of_same_school(self):
        r = self.file(self.t)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertEqual(r["Accept-Ranges"], "bytes")
        self.assertEqual(b"".join(r.streaming_content), self.data)

    def test_range_requests(self):
        n = len(self.data)
        r = self.file(self.a, HTTP_RANGE="bytes=0-9")
        self.assertEqual(r.status_code, 206)
        self.assertEqual(r["Content-Range"], f"bytes 0-9/{n}")
        self.assertEqual(b"".join(r.streaming_content), self.data[:10])
        r = self.file(self.a, HTTP_RANGE="bytes=-5")
        self.assertEqual(r.status_code, 206)
        self.assertEqual(b"".join(r.streaming_content), self.data[-5:])
        r = self.file(self.a, HTTP_RANGE="bytes=5-")
        self.assertEqual(b"".join(r.streaming_content), self.data[5:])
        self.assertEqual(r["Content-Range"], f"bytes 5-{n - 1}/{n}")

    def test_bad_range_gives_416(self):
        n = len(self.data)
        for bad in ("bytes=999999-", "bytes=abc", "items=0-5", "bytes=0-1,5-6"):
            r = self.file(self.a, HTTP_RANGE=bad)
            self.assertEqual(r.status_code, 416, bad)
            self.assertEqual(r["Content-Range"], f"bytes */{n}")

    def test_other_school_gets_404(self):
        r = self.file(self.b)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.json()["ok"])

    def test_requires_token(self):
        r = self.client.get(reverse("api_teacher_book_file", args=[self.book_id]))
        self.assertEqual(r.status_code, 401)

    def test_missing_file_on_disk_is_404(self):
        sub = Subject.objects.get()
        ghost = Book.objects.create(owner=self.ali, subject=sub, title="Ghost", file="books/nothere.pdf", page_count=1)
        r = self.client.get(reverse("api_teacher_book_file", args=[ghost.pk]), **auth(self.a))
        self.assertEqual(r.status_code, 404)

    def test_delete_admin_only_scoped_and_removes_file(self):
        book = Book.objects.get(pk=self.book_id)
        path = book.file.path
        self.assertTrue(os.path.exists(path))
        r = self.delete("api_teacher_book", self.t, [self.book_id])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.delete("api_teacher_book", self.b, [self.book_id]).status_code, 404)
        self.assertTrue(Book.objects.filter(pk=self.book_id).exists())
        self.assertEqual(self.delete("api_teacher_book", self.a, [self.book_id]).status_code, 200)
        self.assertFalse(Book.objects.filter(pk=self.book_id).exists())
        self.assertFalse(os.path.exists(path))
