"""Book Library Step 10: aakhri jaanch (access har URL/API par, upload par rate limit, safai, backup ke liye jaanch).

Chalane ke liye: python manage.py test quiz.tests_step10
Teen login (platform admin bilal, school admin ali, teacher sana) se poora flow aakhir mein hai.
"""
import io
import json
import os
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from . import throttle
from .models import Book, BookPage
from .tests_api_auth import auth
from .tests_book_scan import ScanBase, image_file

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "step10"}}


def age_files(book, days):
    """Test ke liye: book aur us ke pages ki files `days` din purani dikhao."""
    old = (timezone.now() - timedelta(days=days)).timestamp()
    for p in BookPage.objects.filter(book=book):
        os.utime(default_storage.path(p.image.name), (old, old))
    Book.objects.filter(pk=book.pk).update(uploaded=timezone.now() - timedelta(days=days))


@override_settings(CACHES=LOCMEM)
class Step10Base(ScanBase):
    def setUp(self):
        super().setUp()
        self.make_teacher("bilal", "zoya")                 # School B ka teacher
        self.zoya_t = self.login("zoya").json()["token"]

    def ready_api(self, token, pages=2, **data):
        pk = self.api_draft(token, **data)
        for _ in range(pages):
            self.assertEqual(self.api_add(token, pk).status_code, 201)
        r = self.api_json("api_teacher_scan_finish", token, {}, args=[pk])
        self.assertEqual(r.status_code, 200, r.content)
        return Book.objects.get(pk=pk)

    # ---- har scan URL ek ek karke (web)
    def web_calls(self, c, pk):
        j = "application/json"
        return {
            "pages_get": c.get(reverse("scan_pages", args=[pk])).status_code,
            "pages_post": c.post(reverse("scan_pages", args=[pk]), {"image": image_file()}).status_code,
            "page_replace": c.post(reverse("scan_page", args=[pk, 1]), {"image": image_file()}).status_code,
            "page_delete": c.delete(reverse("scan_page", args=[pk, 1])).status_code,
            "reorder": c.post(reverse("scan_reorder", args=[pk]), json.dumps({"order": [1, 2]}), content_type=j).status_code,
            "finish": c.post(reverse("scan_finish", args=[pk])).status_code,
            "image": c.get(reverse("book_page_image", args=[pk, 1])).status_code,
        }

    # ---- aur app ki API
    def api_calls(self, token, pk):
        return {
            "pages_get": self.get("api_teacher_scan_pages", token, [pk]).status_code,
            "pages_post": self.api_add(token, pk).status_code,
            "page_replace": self.client.post(reverse("api_teacher_scan_page", args=[pk, 1]), {"image": image_file()},
                                             **auth(token)).status_code,
            "page_delete": self.delete("api_teacher_scan_page", token, [pk, 1]).status_code,
            "reorder": self.api_json("api_teacher_scan_reorder", token, {"order": [1, 2]}, args=[pk]).status_code,
            "finish": self.api_json("api_teacher_scan_finish", token, {}, args=[pk]).status_code,
            "image": self.get("api_teacher_scan_page_image", token, [pk, 1]).status_code,
        }

    def assertAll(self, calls, want, who):
        self.assertEqual(set(calls.values()), {want}, (who, calls))


class UrlAccessTests(Step10Base):
    def setUp(self):
        super().setUp()
        self.omar_book = self.ready_api(self.omar_t, title="Omar ki")                      # personal
        self.school_book = self.ready_api(self.a, title="School A ki")                     # school
        self.global_book = self.ready_api(self.b, title="Global scan", scope="global")     # global

    def test_anonymous_is_turned_away_everywhere(self):
        anon = self.client
        for book in (self.omar_book, self.school_book, self.global_book):
            for label, status in self.web_calls(anon, book.pk).items():
                self.assertEqual(status, 302, (book.title, label))
            for label, status in {
                "get": anon.get(reverse("api_teacher_scan_pages", args=[book.pk])).status_code,
                "image": anon.get(reverse("api_teacher_scan_page_image", args=[book.pk, 1])).status_code,
                "post": anon.post(reverse("api_teacher_scan_pages", args=[book.pk]), {"image": image_file()}).status_code,
                "finish": anon.post(reverse("api_teacher_scan_finish", args=[book.pk])).status_code,
            }.items():
                self.assertEqual(status, 401, (book.title, label))
        self.assertEqual(anon.get(reverse("scan_books")).status_code, 302)
        self.assertEqual(anon.get(reverse("scan_new")).status_code, 302)
        self.assertEqual(anon.get(reverse("api_teacher_scan_books")).status_code, 401)

    def test_other_school_teacher_gets_404_even_by_url(self):
        web = self.web("zoya")
        for book in (self.omar_book, self.school_book):
            self.assertAll(self.web_calls(web, book.pk), 404, ("zoya web", book.title))
            self.assertAll(self.api_calls(self.zoya_t, book.pk), 404, ("zoya api", book.title))
        r = web.get(reverse("scan_new") + f"?book={self.school_book.pk}")
        self.assertEqual(r.status_code, 404)

    def test_other_school_admin_gets_404_for_teachers_personal_book(self):
        self.assertAll(self.api_calls(self.b, self.omar_book.pk), 404, "bilal api")
        self.assertAll(self.web_calls(self.web("bilal"), self.school_book.pk), 404, "bilal web")

    def test_teacher_cannot_see_another_teachers_personal_book(self):
        self.assertAll(self.web_calls(self.web("sana"), self.omar_book.pk), 404, "sana web")
        self.assertAll(self.api_calls(self.t, self.omar_book.pk), 404, "sana api")

    def test_teacher_can_look_but_not_change_school_and_global_books(self):
        for book in (self.school_book, self.global_book):
            for who, calls in (("web", self.web_calls(self.web("sana"), book.pk)), ("api", self.api_calls(self.t, book.pk))):
                self.assertEqual(calls["pages_get"], 200, (who, book.title))
                self.assertEqual(calls["image"], 200, (who, book.title))
                for label in ("pages_post", "page_replace", "page_delete", "reorder", "finish"):
                    self.assertEqual(calls[label], 403, (who, book.title, label))
            self.assertEqual(book.pages.count(), 2)                 # kuch badla nahi

    def test_school_admin_can_manage_teachers_personal_book_but_not_global(self):
        self.assertEqual(self.get("api_teacher_scan_pages", self.a, [self.omar_book.pk]).status_code, 200)
        self.assertEqual(self.api_add(self.a, self.omar_book.pk).status_code, 201)
        calls = self.api_calls(self.a, self.global_book.pk)
        self.assertEqual((calls["pages_get"], calls["image"]), (200, 200))
        self.assertEqual({calls[k] for k in ("pages_post", "page_delete", "reorder", "finish")}, {403})

    def test_unfinished_global_draft_hidden_from_teachers(self):
        pk = self.api_draft(self.b, scope="global", title="Global adhoori")
        self.assertEqual(self.get("api_teacher_scan_pages", self.t, [pk]).status_code, 404)
        self.assertEqual(self.get("api_teacher_scan_pages", self.zoya_t, [pk]).status_code, 404)
        self.assertEqual(self.get("api_teacher_scan_pages", self.b, [pk]).status_code, 200)

    def test_image_has_no_public_cache_and_no_media_url(self):
        r = self.web("sana").get(reverse("book_page_image", args=[self.school_book.pk, 1]))
        self.assertEqual(r["Content-Type"], "image/webp")
        self.assertIn("private", r["Cache-Control"])
        page = self.school_book.pages.first()
        self.assertNotIn("/media/", reverse("book_page_image", args=[self.school_book.pk, 1]))
        self.assertTrue(page.image.name.startswith("book_pages/"))        # direct media link par bharosa nahi


class GlobalLibraryAccessTests(Step10Base):
    def test_library_pages_only_for_platform_admin(self):
        gb = self.ready_api(self.b, title="Global", scope="global")
        urls = [("get", reverse("library_list")), ("get", reverse("library_edit", args=[gb.pk])),
                ("post", reverse("library_delete", args=[gb.pk]))]
        self.assertEqual(self.client.get(reverse("library_list")).status_code, 302)          # login ke baghair
        for user in ("sana", "omar", "ali", "zoya"):
            web = self.web(user)
            for method, url in urls:
                self.assertEqual(getattr(web, method)(url).status_code, 403, (user, url))
        self.assertTrue(Book.objects.filter(pk=gb.pk).exists())
        self.assertEqual(self.web("bilal").get(reverse("library_list")).status_code, 200)

    def test_global_book_visible_in_every_school(self):
        gb = self.ready_api(self.b, title="Sab ke liye", scope="global")
        for user in ("sana", "ali", "zoya"):
            r = self.web(user).get(reverse("book_list") + "?tab=global")
            self.assertContains(r, "Sab ke liye")
        for token in (self.t, self.a, self.zoya_t):
            self.assertEqual(self.get("api_teacher_scan_pages", token, [gb.pk]).status_code, 200)


class RateLimitTests(Step10Base):
    def test_api_scan_book_limit(self):
        with override_settings(TEACHER_RATE_LIMITS={"scan_book": (2, 3600)}):
            for _ in range(2):
                self.api_draft(self.t)
            r = self.api_json("api_teacher_scan_books", self.t, {"title": "X", "subject_name": "Bio"})
            self.assertEqual((r.status_code, r.json()["code"]), (429, "rate_limited"))
            self.api_draft(self.omar_t)                      # doosre teacher par asar nahi

    def test_web_and_app_share_one_budget(self):
        with override_settings(TEACHER_RATE_LIMITS={"scan_book": (2, 3600)}):
            web = self.web("sana")
            self.web_draft(web)
            self.api_draft(self.t)
            r = web.post(reverse("scan_books"), {"title": "X", "subject_name": "Bio"})
            body = r.json()
            self.assertEqual((r.status_code, body["ok"], body["code"]), (429, False, "rate_limited"))
            self.assertGreater(body["retry_after"], 0)
            r = self.api_json("api_teacher_scan_books", self.t, {"title": "Y", "subject_name": "Bio"})
            self.assertEqual(r.status_code, 429)

    def test_web_page_upload_and_replace_limit_but_delete_is_free(self):
        pk = self.api_draft(self.t)
        web = self.web("sana")
        with override_settings(TEACHER_RATE_LIMITS={"scan_page": (1, 3600)}):
            self.assertEqual(self.web_add(web, pk).status_code, 201)
            r = self.web_add(web, pk)
            self.assertEqual((r.status_code, r.json()["code"]), (429, "rate_limited"))
            self.assertEqual(web.post(reverse("scan_page", args=[pk, 1]), {"image": image_file()}).status_code, 429)
            self.assertEqual(web.delete(reverse("scan_page", args=[pk, 1])).status_code, 200)
        self.assertEqual(Book.objects.get(pk=pk).pages.count(), 0)

    def test_web_pdf_upload_limit(self):
        web = self.web("sana")
        with override_settings(TEACHER_RATE_LIMITS={"upload": (1, 3600)}):
            self.assertEqual(web.post(reverse("book_list"), {}).status_code, 200)       # pehli koshish: form ki galti dikhti hai
            r = web.post(reverse("book_list"), {})
            self.assertEqual(r.status_code, 302)
            r = web.post(reverse("book_list"), {}, follow=True)
            self.assertIn(throttle.MSG_RATE, [str(m) for m in r.context["messages"]])

    def test_global_library_upload_limit(self):
        web = self.web("bilal")
        with override_settings(TEACHER_RATE_LIMITS={"upload": (1, 3600)}):
            self.assertEqual(web.post(reverse("library_list"), {}).status_code, 200)
            self.assertEqual(web.post(reverse("library_list"), {}).status_code, 302)

    def test_zero_means_no_limit(self):
        with override_settings(TEACHER_RATE_LIMITS={"scan_book": (0, 1)}):
            for _ in range(5):
                self.api_draft(self.t)

    def test_get_requests_are_not_counted(self):
        with override_settings(TEACHER_RATE_LIMITS={"scan_book": (1, 3600)}):
            web = self.web("sana")
            for _ in range(5):
                self.assertEqual(web.get(reverse("scan_books")).status_code, 200)
            self.web_draft(web)


class CleanupTests(Step10Base):
    def run_cleanup(self, *args):
        out = io.StringIO()
        call_command("cleanup_scan_drafts", *args, stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def draft_with_pages(self, token=None, pages=2, **data):
        pk = self.api_draft(token or self.t, **data)
        for _ in range(pages):
            self.api_add(token or self.t, pk)
        return Book.objects.get(pk=pk)

    def names(self, book):
        return list(book.pages.values_list("image", flat=True))

    def test_old_draft_removed_with_its_images(self):
        book = self.draft_with_pages()
        names = self.names(book)
        self.assertTrue(all(default_storage.exists(n) for n in names) and len(names) == 2)
        age_files(book, 20)
        self.run_cleanup()
        self.assertFalse(Book.objects.filter(pk=book.pk).exists())
        self.assertEqual(BookPage.objects.filter(book_id=book.pk).count(), 0)
        self.assertFalse(any(default_storage.exists(n) for n in names))

    def test_fresh_draft_kept(self):
        book = self.draft_with_pages()
        age_files(book, 3)
        self.run_cleanup()
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())
        self.assertTrue(all(default_storage.exists(n) for n in self.names(book)))

    def test_recent_page_keeps_old_draft_alive(self):
        book = self.draft_with_pages()
        age_files(book, 20)
        self.api_add(self.t, book.pk)                       # kal hi naya page aaya: abhi chal raha kaam hai
        self.run_cleanup()
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())

    def test_days_option(self):
        book = self.draft_with_pages()
        age_files(book, 3)
        self.run_cleanup("--days", "2")
        self.assertFalse(Book.objects.filter(pk=book.pk).exists())

    def test_ready_scan_and_pdf_books_never_touched(self):
        ready = self.ready_api(self.t, title="Tayyar")
        age_files(ready, 400)
        pdf = self.school_a
        Book.objects.filter(pk=pdf.pk).update(uploaded=timezone.now() - timedelta(days=400))
        self.run_cleanup()
        self.assertTrue(Book.objects.filter(pk__in=[ready.pk, pdf.pk]).count() == 2)
        self.assertTrue(all(default_storage.exists(n) for n in self.names(ready)))

    def test_dry_run_changes_nothing(self):
        book = self.draft_with_pages()
        age_files(book, 20)
        orphan = default_storage.save("book_pages/9999/orphan.webp", ContentFile(b"x"))
        os.utime(default_storage.path(orphan), (1, 1))
        out = self.run_cleanup("--dry-run")
        self.assertIn("[dry-run]", out)
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())
        self.assertTrue(default_storage.exists(orphan))

    def test_orphan_files_removed_only_when_old_and_unreferenced(self):
        ready = self.ready_api(self.t, title="Tayyar")
        age_files(ready, 30)                                           # purani lekin database mein hai
        old = default_storage.save("book_pages/9999/old.webp", ContentFile(b"x"))
        new = default_storage.save("book_pages/9999/new.webp", ContentFile(b"x"))
        os.utime(default_storage.path(old), (1, 1))
        self.run_cleanup()
        self.assertFalse(default_storage.exists(old))
        self.assertTrue(default_storage.exists(new))
        self.assertTrue(all(default_storage.exists(n) for n in self.names(ready)))

    def test_empty_folder_removed(self):
        old = default_storage.save("book_pages/9998/only.webp", ContentFile(b"x"))
        os.utime(default_storage.path(old), (1, 1))
        self.run_cleanup()
        self.assertFalse(os.path.isdir(default_storage.path("book_pages/9998")))

    def test_nothing_to_do_is_fine(self):
        self.assertIn("0 draft, 0 bina rishte", self.run_cleanup())


class DeleteRemovesImagesTests(Step10Base):
    def test_web_delete_removes_images(self):
        book = self.ready_api(self.t, title="Meri")
        names = list(book.pages.values_list("image", flat=True))
        r = self.web("sana").post(reverse("book_delete", args=[book.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertFalse(any(default_storage.exists(n) for n in names))

    def test_api_delete_removes_images(self):
        book = self.ready_api(self.t, title="Meri")
        names = list(book.pages.values_list("image", flat=True))
        self.assertEqual(self.delete("api_teacher_book", self.t, [book.pk]).status_code, 200)
        self.assertFalse(any(default_storage.exists(n) for n in names))

    def test_orm_and_queryset_delete_also_remove_images(self):
        a = self.ready_api(self.t, title="A")
        b = self.ready_api(self.t, title="B")
        names = list(a.pages.values_list("image", flat=True)) + list(b.pages.values_list("image", flat=True))
        with self.captureOnCommitCallbacks(execute=True):
            a.delete()
            Book.objects.filter(pk=b.pk).delete()
        self.assertFalse(any(default_storage.exists(n) for n in names))

    def test_single_page_row_delete_removes_its_image(self):
        book = self.ready_api(self.t, pages=2)
        page = book.pages.first()
        name = page.image.name
        with self.captureOnCommitCallbacks(execute=True):
            page.delete()
        self.assertFalse(default_storage.exists(name))
        self.assertTrue(default_storage.exists(book.pages.get().image.name))

    def test_rolled_back_delete_keeps_images(self):
        book = self.ready_api(self.t, pages=1)
        name = book.pages.get().image.name
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    book.delete()
                    raise RuntimeError("rollback")
            except RuntimeError:
                pass
        self.assertTrue(default_storage.exists(name))
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())

    def test_global_delete_by_teacher_refused_and_images_stay(self):
        gb = self.ready_api(self.b, title="Global", scope="global")
        names = list(gb.pages.values_list("image", flat=True))
        self.assertEqual(self.web("sana").post(reverse("book_delete", args=[gb.pk])).status_code, 403)
        self.assertEqual(self.delete("api_teacher_book", self.t, [gb.pk]).status_code, 403)
        self.assertTrue(all(default_storage.exists(n) for n in names))


class CheckScanMediaTests(Step10Base):
    def run_check(self):
        out = io.StringIO()
        call_command("check_scan_media", stdout=out, stderr=io.StringIO())
        return out.getvalue()

    def test_ok(self):
        self.ready_api(self.t)
        self.assertIn("Theek: 2 scan pages", self.run_check())

    def test_missing_image_is_reported(self):
        book = self.ready_api(self.t)
        default_storage.delete(book.pages.first().image.name)
        with self.assertRaises(CommandError):
            self.run_check()

    def test_wrong_page_count_is_reported(self):
        book = self.ready_api(self.t)
        Book.objects.filter(pk=book.pk).update(page_count=99)
        with self.assertRaises(CommandError):
            self.run_check()

    def test_drafts_page_count_not_checked(self):
        pk = self.api_draft(self.t)
        self.api_add(self.t, pk)
        self.assertIn("Theek", self.run_check())


class ThreeLoginFlowTests(Step10Base):
    """Platform admin (bilal), school admin (ali), teacher (sana): upload se access aur delete tak poora flow."""

    def test_full_flow(self):
        admin, school_admin, teacher, other_school = self.web("bilal"), self.web("ali"), self.web("sana"), self.web("zoya")

        # 1. platform admin: global scan book (web)
        gid = self.web_draft(admin, title="Global Science", subject_name="Science", scope="global", class_name="5")
        for _ in range(2):
            self.assertEqual(self.web_add(admin, gid).status_code, 201)
        self.assertEqual(admin.post(reverse("scan_finish", args=[gid])).status_code, 200)
        for client in (school_admin, teacher, other_school):
            self.assertContains(client.get(reverse("book_list") + "?tab=global"), "Global Science")
            r = client.get(reverse("book_page_image", args=[gid, 2]))
            self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/webp"))
        self.assertEqual(self.web_add(teacher, gid).status_code, 403)       # teacher global ko badal nahi sakta

        # 2. teacher: apni scan book, pages ki tarteeb badalna aur ek page hatana
        tid = self.web_draft(teacher, title="Sana ki scan")
        for _ in range(3):
            self.assertEqual(self.web_add(teacher, tid).status_code, 201)
        r = teacher.post(reverse("scan_reorder", args=[tid]), json.dumps({"order": [3, 1, 2]}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(teacher.post(reverse("scan_finish", args=[tid])).status_code, 200)
        self.assertEqual(teacher.delete(reverse("scan_page", args=[tid, 2])).status_code, 200)
        self.assertEqual([p["number"] for p in teacher.get(reverse("scan_pages", args=[tid])).json()["pages"]], [1, 2])

        # 3. kaun dekh sakta hai
        self.assertEqual(self.get("api_teacher_scan_pages", self.a, [tid]).status_code, 200)             # apne school ka admin
        self.assertEqual(self.get("api_teacher_scan_pages", self.omar_t, [tid]).status_code, 404)        # doosra teacher
        self.assertEqual(self.get("api_teacher_scan_pages", self.zoya_t, [tid]).status_code, 404)        # doosra school
        self.assertEqual(self.get("api_teacher_scan_pages", self.b, [tid]).status_code, 404)             # doosre school ka admin

        # 4. delete: teacher apni book hataye, global bachi rahe
        names = list(BookPage.objects.filter(book_id=tid).values_list("image", flat=True))
        self.assertEqual(teacher.post(reverse("book_delete", args=[tid])).status_code, 302)
        self.assertFalse(any(default_storage.exists(n) for n in names))
        self.assertEqual(teacher.post(reverse("book_delete", args=[gid])).status_code, 403)
        self.assertEqual(admin.post(reverse("library_delete", args=[gid])).status_code, 302)
        self.assertFalse(Book.objects.filter(pk=gid).exists())
