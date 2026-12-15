"""Book Library Step 5: scan pages ka server (web + teacher API). Chalane ke liye: python manage.py test quiz.tests_book_scan"""
import io
import json
from unittest import mock

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image

from . import billing
from .forms import QuickPaperForm
from .models import Book, BookPage, Chapter, Plan, Subject
from .tests_api_auth import auth
from .tests_book_access import AccessBase


def image_file(width=800, height=1000, fmt="JPEG", name=None, exif_orientation=None):
    img = Image.new("RGB", (width, height), (240, 240, 230))
    for x in range(0, width, 40):                       # kuch lakeeren, taake image khali na ho
        for y in range(0, height, 5):
            img.putpixel((x, y), (10, 10, 10))
    buf = io.BytesIO()
    kw = {}
    if exif_orientation:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kw["exif"] = exif
    img.save(buf, fmt, **kw)
    ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[fmt]
    return SimpleUploadedFile(name or f"p.{ext}", buf.getvalue(), content_type=f"image/{ext}")


class ScanBase(AccessBase):
    def setUp(self):
        super().setUp()
        Plan.objects.filter(code="free").update(max_books=0)    # Free plan ki 5 books ki had in tests mein na lage
        self.make_teacher("ali", "omar")                # School A ka doosra teacher
        self.omar = type(self.sana).objects.get(username="omar")
        self.omar_t = self.login("omar").json()["token"]

    # ---- API
    def api_json(self, name, token, data, args=None):
        return self.client.post(reverse(name, args=args), json.dumps(data), content_type="application/json", **auth(token))

    def api_draft(self, token, **data):
        data = {"title": "Scan Bio", "subject_name": "Biology", **data}
        r = self.api_json("api_teacher_scan_books", token, data)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["book"]["id"]

    def api_add(self, token, pk, f=None, **extra):
        return self.client.post(reverse("api_teacher_scan_pages", args=[pk]), {"image": f or image_file(), **extra}, **auth(token))

    def api_pages(self, token, pk):
        r = self.get("api_teacher_scan_pages", token, [pk])
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["pages"]

    # ---- web
    def web_draft(self, client, **data):
        data = {"title": "Scan Bio", "subject_name": "Biology", **data}
        r = client.post(reverse("scan_books"), data)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["book"]["id"]

    def web_add(self, client, pk, f=None, **extra):
        return client.post(reverse("scan_pages", args=[pk]), {"image": f or image_file(), **extra})

    def exists(self, page):
        return default_storage.exists(page.image.name)


class DraftCreationTests(ScanBase):
    def test_teacher_draft_is_personal_scan_draft(self):
        pk = self.api_draft(self.t)
        b = Book.objects.get(pk=pk)
        self.assertEqual((b.scope, b.source, b.status, b.owner, b.page_count), ("personal", "scan", "draft", self.sana, 0))
        self.assertFalse(b.file)
        self.assertEqual(b.subject.name, "Biology")            # naam se school ka subject bana
        self.assertEqual(b.subject.owner.profile.school, self.sana.profile.school)

    def test_admin_draft_is_school(self):
        self.assertEqual(Book.objects.get(pk=self.api_draft(self.a)).scope, Book.SCHOOL)

    def test_existing_subject_reused_by_id_and_name(self):
        sid = Subject.objects.create(owner=self.ali, name="Physics").pk
        pk = self.api_draft(self.t, subject=sid, subject_name="")
        self.assertEqual(Book.objects.get(pk=pk).subject_id, sid)
        pk2 = self.api_draft(self.t, subject_name="physics")
        self.assertEqual(Book.objects.get(pk=pk2).subject_id, sid)

    def test_global_only_platform_admin(self):
        r = self.api_json("api_teacher_scan_books", self.t, {"title": "G", "subject_name": "Bio", "scope": "global"})
        self.assertEqual(r.status_code, 403)
        r = self.api_json("api_teacher_scan_books", self.a, {"title": "G", "subject_name": "Bio", "scope": "global"})
        self.assertEqual(r.status_code, 403)                  # school admin bhi nahi
        r = self.api_json("api_teacher_scan_books", self.b, {"title": "G", "subject_name": "Bio", "scope": "global"})
        self.assertEqual(r.status_code, 201, r.content)
        b = Book.objects.get(pk=r.json()["book"]["id"])
        self.assertEqual((b.scope, b.subject_id, b.subject_name), ("global", None, "Bio"))

    def test_teacher_cannot_make_school_book(self):
        r = self.api_json("api_teacher_scan_books", self.t, {"title": "S", "subject_name": "Bio", "scope": "school"})
        self.assertEqual(r.status_code, 403)

    def test_title_and_subject_required(self):
        self.assertEqual(self.api_json("api_teacher_scan_books", self.t, {"subject_name": "Bio"}).status_code, 400)
        self.assertEqual(self.api_json("api_teacher_scan_books", self.t, {"title": "X"}).status_code, 400)

    def test_plan_limit_applies_but_not_for_global(self):
        with mock.patch.object(billing, "check_add_book", return_value="Plan ki had poori."):
            r = self.api_json("api_teacher_scan_books", self.t, {"title": "X", "subject_name": "Bio"})
            self.assertEqual((r.status_code, r.json()["code"]), (403, "plan_limit"))
            r = self.api_json("api_teacher_scan_books", self.b, {"title": "G", "subject_name": "Bio", "scope": "global"})
            self.assertEqual(r.status_code, 201)

    def test_web_draft_and_drafts_list(self):
        web = self.web("sana")
        pk = self.web_draft(web)
        self.assertEqual(web.get(reverse("scan_books")).json()["drafts"][0]["id"], pk)
        self.assertEqual(self.get("api_teacher_scan_books", self.t).json()["drafts"][0]["id"], pk)
        self.assertEqual(self.get("api_teacher_scan_books", self.omar_t).json()["drafts"], [])     # doosre teacher ke nahi


class UploadTests(ScanBase):
    def test_jpg_and_png_saved_as_webp(self):
        pk = self.api_draft(self.t)
        for fmt in ("JPEG", "PNG"):
            r = self.api_add(self.t, pk, image_file(900, 1200, fmt))
            self.assertEqual(r.status_code, 201, r.content)
        pages = list(BookPage.objects.filter(book_id=pk))
        self.assertEqual([p.number for p in pages], [1, 2])
        for p in pages:
            self.assertTrue(p.image.name.endswith(".webp"))
            with p.image.open("rb") as fh:
                data = fh.read()
            self.assertEqual(Image.open(io.BytesIO(data)).format, "WEBP")
            self.assertEqual((p.width, p.height, p.size), (900, 1200, len(data)))
        self.assertEqual(Book.objects.get(pk=pk).page_count, 2)

    def test_long_side_limited_to_2000(self):
        pk = self.api_draft(self.t)
        r = self.api_add(self.t, pk, image_file(3000, 4000))
        page = r.json()["page"]
        self.assertEqual((page["width"], page["height"]), (1500, 2000))

    def test_exif_rotation_fixed(self):
        pk = self.api_draft(self.t)
        page = self.api_add(self.t, pk, image_file(1200, 800, exif_orientation=6)).json()["page"]
        self.assertEqual((page["width"], page["height"]), (800, 1200))

    def test_non_image_rejected_and_nothing_saved(self):
        pk = self.api_draft(self.t)
        bad = SimpleUploadedFile("a.jpg", b"%PDF-1.4 not an image" * 20, content_type="image/jpeg")
        r = self.api_add(self.t, pk, bad)
        self.assertEqual((r.status_code, r.json()["code"]), (400, "bad_image"))
        self.assertFalse(BookPage.objects.filter(book_id=pk).exists())
        r = self.client.post(reverse("api_teacher_scan_pages", args=[pk]), {}, **auth(self.t))
        self.assertEqual((r.status_code, r.json()["code"]), (400, "no_image"))

    @override_settings(SCAN_MAX_PAGE_MB=0.001)
    def test_page_size_limit(self):
        pk = self.api_draft(self.t)
        r = self.api_add(self.t, pk, image_file(900, 1200, "PNG"))
        self.assertEqual((r.status_code, r.json()["code"]), (413, "too_large"))

    @override_settings(SCAN_MAX_PAGES=2)
    def test_book_page_limit(self):
        pk = self.api_draft(self.t)
        self.assertEqual(self.api_add(self.t, pk).status_code, 201)
        self.assertEqual(self.api_add(self.t, pk).status_code, 201)
        r = self.api_add(self.t, pk)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "too_many_pages"))
        self.assertEqual(BookPage.objects.filter(book_id=pk).count(), 2)

    def test_number_makes_retry_safe(self):
        pk = self.api_draft(self.t)
        self.assertEqual(self.api_add(self.t, pk, number=1).status_code, 201)
        r = self.api_add(self.t, pk, number=1)                  # retry: page pehle ban chuka
        self.assertEqual((r.status_code, r.json()["code"], r.json()["next_number"]), (409, "page_exists", 2))
        self.assertEqual(BookPage.objects.filter(book_id=pk).count(), 1)
        self.assertEqual(self.api_add(self.t, pk, number=2).status_code, 201)
        self.assertEqual(self.api_add(self.t, pk, number="x").status_code, 400)

    def test_web_upload_same_rules(self):
        web = self.web("sana")
        pk = self.web_draft(web)
        r = self.web_add(web, pk, image_file(3000, 2000, "PNG"))
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["page"]["width"], r.json()["page"]["height"]), (2000, 1333))
        bad = SimpleUploadedFile("a.png", b"hello" * 100, content_type="image/png")
        self.assertEqual(self.web_add(web, pk, bad).status_code, 400)

    def test_pdf_book_has_no_pages_api(self):
        r = self.get("api_teacher_scan_pages", self.a, [self.school_a.pk])
        self.assertEqual((r.status_code, r.json()["code"]), (400, "not_scan"))
        r = self.api_add(self.a, self.school_a.pk)
        self.assertEqual(r.status_code, 400)


class PageEditTests(ScanBase):
    def book_with(self, widths):
        pk = self.api_draft(self.t)
        for w in widths:
            self.assertEqual(self.api_add(self.t, pk, image_file(w, 500)).status_code, 201)
        return pk

    def widths(self, pk):
        return [p["width"] for p in self.api_pages(self.t, pk)]

    def test_delete_renumbers_and_removes_file(self):
        pk = self.book_with([201, 202, 203, 204])
        victim = BookPage.objects.get(book_id=pk, number=2)
        name = victim.image.name
        r = self.delete("api_teacher_scan_page", self.t, [pk, 2])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertFalse(default_storage.exists(name))
        self.assertEqual([p.number for p in BookPage.objects.filter(book_id=pk)], [1, 2, 3])
        self.assertEqual(self.widths(pk), [201, 203, 204])
        self.assertEqual(Book.objects.get(pk=pk).page_count, 3)
        self.assertEqual(self.delete("api_teacher_scan_page", self.t, [pk, 9]).status_code, 404)
        self.delete("api_teacher_scan_page", self.t, [pk, 1])           # pehla page hatao
        self.assertEqual(self.widths(pk), [203, 204])
        self.assertEqual(self.api_add(self.t, pk, image_file(205, 500)).json()["page"]["number"], 3)

    def test_reorder(self):
        pk = self.book_with([201, 202, 203])
        r = self.api_json("api_teacher_scan_reorder", self.t, {"order": [3, 1, 2]}, [pk])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.widths(pk), [203, 201, 202])
        self.assertEqual([p["number"] for p in r.json()["pages"]], [1, 2, 3])
        for bad in ([1, 2], [1, 1, 2], [1, 2, 4], "abc", [1, "x", 3]):
            r = self.api_json("api_teacher_scan_reorder", self.t, {"order": bad}, [pk])
            self.assertEqual(r.status_code, 400, bad)
        self.assertEqual(self.widths(pk), [203, 201, 202])             # galat tarteeb se kuch nahi badla

    def test_web_reorder_form_and_json(self):
        pk = self.book_with([201, 202, 203])
        web = self.web("sana")
        r = web.post(reverse("scan_reorder", args=[pk]), json.dumps({"order": [2, 3, 1]}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.widths(pk), [202, 203, 201])
        r = web.post(reverse("scan_reorder", args=[pk]), {"order": "3,1,2"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.widths(pk), [201, 202, 203])

    def test_replace_keeps_number_and_removes_old_file(self):
        pk = self.book_with([201, 202])
        old = BookPage.objects.get(book_id=pk, number=2).image.name
        r = self.client.post(reverse("api_teacher_scan_page", args=[pk, 2]), {"image": image_file(333, 500)}, **auth(self.t))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.widths(pk), [201, 333])
        self.assertFalse(default_storage.exists(old))
        self.assertTrue(default_storage.exists(BookPage.objects.get(book_id=pk, number=2).image.name))

    def test_finish(self):
        pk = self.api_draft(self.t)
        r = self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        self.assertEqual((r.status_code, r.json()["code"]), (409, "no_pages"))
        self.api_add(self.t, pk)
        self.api_add(self.t, pk)
        r = self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        self.assertEqual(r.status_code, 200, r.content)
        b = Book.objects.get(pk=pk)
        self.assertEqual((b.status, b.page_count), ("ready", 2))

    def test_structure_locked_once_chapters_or_questions_exist(self):
        pk = self.book_with([201, 202, 203])
        self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        self.assertEqual(self.api_add(self.t, pk).status_code, 201)         # abhi koi chapter/sawal nahi: theek
        Chapter.objects.create(book_id=pk, title="C1", start_page=1, end_page=2)
        r = self.api_add(self.t, pk)
        self.assertEqual((r.status_code, r.json()["code"]), (409, "locked"))
        self.assertEqual(self.delete("api_teacher_scan_page", self.t, [pk, 1]).status_code, 409)
        self.assertEqual(self.api_json("api_teacher_scan_reorder", self.t, {"order": [2, 1, 3, 4]}, [pk]).status_code, 409)
        r = self.client.post(reverse("api_teacher_scan_page", args=[pk, 1]), {"image": image_file(300, 500)}, **auth(self.t))
        self.assertEqual(r.status_code, 200)                                 # dobara photo phir bhi ho sakti hai


class AccessTests(ScanBase):
    def test_other_school_and_other_teacher_cannot_touch_draft(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        for token in (self.b, self.omar_t, self.a):          # doosra school, doosra teacher, apne school ka admin bhi nahi
            self.assertEqual(self.get("api_teacher_scan_pages", token, [pk]).status_code, 404)
            self.assertEqual(self.api_add(token, pk).status_code, 404)
            self.assertEqual(self.get("api_teacher_scan_page_image", token, [pk, 1]).status_code, 404)
            self.assertEqual(self.api_json("api_teacher_scan_finish", token, {}, [pk]).status_code, 404)
            self.assertEqual(self.delete("api_teacher_scan_page", token, [pk, 1]).status_code, 404)
        web = self.web("bilal")
        self.assertEqual(web.get(reverse("book_page_image", args=[pk, 1])).status_code, 404)
        self.assertEqual(web.get(reverse("scan_pages", args=[pk])).status_code, 404)

    def test_finished_personal_book_visible_to_own_admin_only(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        self.assertEqual(len(self.api_pages(self.a, pk)), 1)                 # school admin dekh sakta hai
        self.assertEqual(self.get("api_teacher_scan_pages", self.omar_t, [pk]).status_code, 404)
        self.assertEqual(self.get("api_teacher_scan_pages", self.b, [pk]).status_code, 404)

    def test_teacher_cannot_edit_school_book_but_can_view(self):
        pk = self.api_draft(self.a)
        self.api_add(self.a, pk)
        self.api_json("api_teacher_scan_finish", self.a, {}, [pk])
        self.assertEqual(self.get("api_teacher_scan_page_image", self.t, [pk, 1]).status_code, 200)
        self.assertEqual(self.api_add(self.t, pk).status_code, 403)
        self.assertEqual(self.delete("api_teacher_scan_page", self.t, [pk, 1]).status_code, 403)
        self.assertEqual(self.api_json("api_teacher_scan_reorder", self.t, {"order": [1]}, [pk]).status_code, 403)
        self.assertEqual(self.get("api_teacher_scan_page_image", self.b, [pk, 1]).status_code, 404)

    def test_global_scan_book_visible_to_all_schools_editable_by_platform_admin_only(self):
        pk = self.api_draft(self.b, scope="global")
        self.api_add(self.b, pk)
        self.assertEqual(self.get("api_teacher_scan_page_image", self.t, [pk, 1]).status_code, 404)    # draft: chhupi
        self.api_json("api_teacher_scan_finish", self.b, {}, [pk])
        for token in (self.t, self.a, self.omar_t):
            self.assertEqual(self.get("api_teacher_scan_page_image", token, [pk, 1]).status_code, 200)
            self.assertEqual(self.api_add(token, pk).status_code, 403)
            self.assertEqual(self.delete("api_teacher_scan_page", token, [pk, 1]).status_code, 403)
        self.assertEqual(self.api_add(self.b, pk).status_code, 201)

    def test_image_needs_login(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        r = self.client.get(reverse("api_teacher_scan_page_image", args=[pk, 1]))
        self.assertEqual(r.status_code, 401)
        r = self.client.get(reverse("book_page_image", args=[pk, 1]))             # bina login
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])
        self.assertEqual(self.client.post(reverse("scan_pages", args=[pk])).status_code, 302)
        self.assertEqual(self.client.post(reverse("scan_books"), {"title": "x", "subject_name": "y"}).status_code, 302)

    def test_image_headers_and_etag(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        web = self.web("sana")
        url = reverse("book_page_image", args=[pk, 1])
        r = web.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/webp")
        self.assertIn("private", r["Cache-Control"])
        self.assertEqual(Image.open(io.BytesIO(b"".join(r.streaming_content))).format, "WEBP")
        r2 = web.get(url, HTTP_IF_NONE_MATCH=r["ETag"])
        self.assertEqual(r2.status_code, 304)
        self.client.post(reverse("api_teacher_scan_page", args=[pk, 1]), {"image": image_file(333, 500)}, **auth(self.t))
        self.assertEqual(web.get(url, HTTP_IF_NONE_MATCH=r["ETag"]).status_code, 200)    # badalne par naya ETag

    def test_web_csrf_style_methods(self):
        pk = self.web_draft(self.web("sana"))
        web = self.web("sana")
        self.assertEqual(web.get(reverse("scan_reorder", args=[pk])).status_code, 405)
        self.assertEqual(web.get(reverse("scan_finish", args=[pk])).status_code, 405)


class ListAndDeleteTests(ScanBase):
    def test_draft_hidden_from_lists_until_finished(self):
        web = self.web("sana")
        pk = self.web_draft(web, title="Meri Scan Kitab")
        self.web_add(web, pk)
        # adhoori book "adhoori scan books" card mein dikhti hai, lekin kitabon ki list (items) mein nahi
        listed = lambda: [b.title for b in web.get(reverse("book_list"), {"tab": "mine"}).context["items"]]
        self.assertNotIn("Meri Scan Kitab", listed())
        titles = [b["title"] for b in self.get("api_teacher_books", self.t).json()["books"]]
        self.assertNotIn("Meri Scan Kitab", titles)
        self.assertEqual(self.get("api_teacher_book", self.omar_t, [pk]).status_code, 404)
        web.post(reverse("scan_finish", args=[pk]))
        self.assertIn("Meri Scan Kitab", listed())
        titles = [b["title"] for b in self.get("api_teacher_books", self.t).json()["books"]]
        self.assertIn("Meri Scan Kitab", titles)
        self.assertEqual(self.get("api_teacher_scan_books", self.t).json()["drafts"], [])

    def test_draft_not_in_quick_paper_or_generate(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        form = QuickPaperForm(user=self.sana)
        self.assertNotIn(pk, [b.pk for b in form.fields["book"].queryset])
        web = self.web("sana")
        r = web.post(reverse("book_generate", args=[pk]), {})
        self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse("api_teacher_generate", args=[pk]), json.dumps({}), content_type="application/json", **auth(self.t))
        self.assertEqual((r.status_code, r.json()["code"]), (409, "book_not_ready"))

    def test_scan_book_has_no_pdf(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        self.assertEqual(self.get("api_teacher_book_file", self.t, [pk]).status_code, 404)
        self.assertEqual(self.web("sana").get(reverse("book_file", args=[pk])).status_code, 404)

    def test_delete_book_removes_all_page_images(self):
        for how in ("web", "api"):
            pk = self.api_draft(self.t)
            for _ in range(3):
                self.api_add(self.t, pk)
            self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
            pages = list(BookPage.objects.filter(book_id=pk))
            self.assertTrue(all(self.exists(p) for p in pages))
            if how == "web":
                self.assertEqual(self.web("sana").post(reverse("book_delete", args=[pk])).status_code, 302)
            else:
                self.assertEqual(self.delete("api_teacher_book", self.t, [pk]).status_code, 200)
            self.assertFalse(Book.objects.filter(pk=pk).exists())
            self.assertFalse(BookPage.objects.filter(book_id=pk).exists())
            self.assertFalse(any(self.exists(p) for p in pages), how)

    def test_global_library_delete_removes_images(self):
        pk = self.api_draft(self.b, scope="global")
        self.api_add(self.b, pk)
        page = BookPage.objects.get(book_id=pk)
        web = self.web("bilal")
        self.assertEqual(web.post(reverse("library_delete", args=[pk])).status_code, 302)
        self.assertFalse(self.exists(page))

    def test_old_pdf_books_unchanged(self):
        web = self.web("sana")
        r = web.get(reverse("book_list"), {"tab": "school"})
        self.assertContains(r, "A school")
        d = self.get("api_teacher_book", self.t, [self.school_a.pk]).json()["book"]
        self.assertEqual(d["page_count"], 20)
        self.assertEqual(web.get(reverse("book_detail", args=[self.school_a.pk])).status_code, 200)


class RateLimitTests(ScanBase):
    @override_settings(TEACHER_RATE_LIMITS={"scan_page": (2, 3600)})
    def test_page_upload_rate_limited(self):
        pk = self.api_draft(self.t)
        self.assertEqual(self.api_add(self.t, pk).status_code, 201)
        self.assertEqual(self.api_add(self.t, pk).status_code, 201)
        self.assertEqual(self.api_add(self.t, pk).status_code, 429)


class ScanPageViewTests(ScanBase):
    """Book Library Step 6: web par camera scan ka page (JS ka logic scripts/test_scan_core.js mein)."""

    def test_page_opens_with_scope_by_role(self):
        r = self.web("sana").get(reverse("scan_new"))
        self.assertEqual(r.status_code, 200)
        cfg = r.context["config"]
        self.assertEqual((cfg["scope"], cfg["book"]), ("personal", None))
        self.assertEqual(cfg["limits"]["max_pages"], 400)
        self.assertIn("Bio", [s["name"] for s in cfg["subjects"]])
        self.assertContains(r, "createScanCore")
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertEqual(self.web("ali").get(reverse("scan_new")).context["config"]["scope"], "school")

    def test_global_scope_only_for_platform_admin(self):
        url = reverse("scan_new") + "?scope=global"
        self.assertEqual(self.web("bilal").get(url).context["config"]["scope"], "global")
        self.assertEqual(self.web("sana").get(url).context["config"]["scope"], "personal")
        self.assertEqual(self.web("ali").get(url).context["config"]["scope"], "school")

    def test_login_required(self):
        r = self.client.get(reverse("scan_new"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    def test_resume_own_draft_only(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        url = reverse("scan_new") + f"?book={pk}"
        r = self.web("sana").get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.context["config"]["book"]["id"], r.context["config"]["book"]["page_count"]), (pk, 1))
        for who in ("omar", "bilal", "ali"):           # doosra teacher, doosra school, apne school ka admin
            self.assertEqual(self.web(who).get(url).status_code, 404, who)

    def test_finished_or_pdf_book_not_resumable(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        self.api_json("api_teacher_scan_finish", self.t, {}, [pk])
        r = self.web("sana").get(reverse("scan_new") + f"?book={pk}")
        self.assertRedirects(r, reverse("book_detail", args=[pk]), fetch_redirect_response=False)
        r = self.web("ali").get(reverse("scan_new") + f"?book={self.school_a.pk}")
        self.assertEqual(r.status_code, 404)

    def test_book_list_shows_my_drafts_and_scan_button(self):
        pk = self.api_draft(self.t, title="Adhoori Kitab")
        r = self.web("sana").get(reverse("book_list"), {"tab": "mine"})
        self.assertContains(r, "Adhoori Kitab")
        self.assertContains(r, reverse("scan_new") + f"?book={pk}")
        self.assertContains(r, reverse("scan_new"))
        self.assertNotContains(self.web("omar").get(reverse("book_list"), {"tab": "mine"}), "Adhoori Kitab")
        self.assertNotContains(self.web("ali").get(reverse("book_list"), {"tab": "mine"}), "Adhoori Kitab")

    def test_library_page_has_global_scan_button(self):
        self.assertContains(self.web("bilal").get(reverse("library_list")), "scope=global")
