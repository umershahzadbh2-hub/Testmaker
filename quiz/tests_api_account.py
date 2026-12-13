"""Phase T13: teachers, school + logo, naam, password, delete-account ke tests.
Chalane ke liye: python manage.py test quiz.tests_api_account"""
import io
import json

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from . import access
from .models import Book, GenerationJob, Paper, Profile, Question, School, Subject, TeacherPushToken
from .tests_api_auth import PW, auth
from .tests_api_library import LibraryBase, pdf_bytes

NEW_PW = "Another-Str0ng-77"


def png(color="red"):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "PNG")
    return buf.getvalue()


class AccountBase(LibraryBase):
    def jpost(self, name, token, data=None, args=None):
        return self.client.post(reverse(name, args=args), data=json.dumps(data or {}),
                                content_type="application/json", **auth(token))

    def jget(self, name, token, args=None):
        return self.client.get(reverse(name, args=args), **auth(token))


class TeachersTests(AccountBase):
    def test_admin_lists_members(self):
        r = self.jget("api_teacher_teachers", self.a)
        self.assertEqual(r.status_code, 200, r.content)
        rows = {t["username"]: t for t in r.json()["teachers"]}
        self.assertEqual(set(rows), {"ali", "sana"})              # School B ke log nahi
        self.assertTrue(rows["ali"]["is_me"] and rows["ali"]["is_admin"])
        self.assertEqual(rows["sana"]["role"], "teacher")

    def test_teacher_gets_403_everywhere(self):
        self.assertEqual(self.jget("api_teacher_teachers", self.t).status_code, 403)
        self.assertEqual(self.jpost("api_teacher_teachers", self.t, {"username": "x", "password": NEW_PW}).status_code, 403)
        self.assertEqual(self.jpost("api_teacher_teacher_toggle", self.t, args=[self.sana.pk]).status_code, 403)
        self.assertFalse(User.objects.filter(username="x").exists())

    def test_create_teacher_logs_in_and_must_change_password(self):
        r = self.jpost("api_teacher_teachers", self.a, {"username": "hina", "password": NEW_PW, "first_name": " Hina "})
        self.assertEqual(r.status_code, 201, r.content)
        t = r.json()["teacher"]
        self.assertEqual((t["role"], t["first_name"], t["must_change_password"]), ("teacher", "Hina", True))
        prof = Profile.objects.get(user__username="hina")
        self.assertEqual(prof.school, access.school_of(self.ali))
        body = self.login("hina", NEW_PW).json()
        self.assertTrue(body["me"]["must_change_password"])
        self.assertFalse(body["me"]["is_admin"])

    def test_create_validations(self):
        r = self.jpost("api_teacher_teachers", self.a, {"username": "ali", "password": NEW_PW})
        self.assertEqual(r.status_code, 400)                      # username pehle se hai
        r = self.jpost("api_teacher_teachers", self.a, {"username": "new1", "password": "123"})
        self.assertEqual(r.status_code, 400)                      # kamzor password
        r = self.jpost("api_teacher_teachers", self.a, {"username": "bad name!", "password": NEW_PW})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(r.json()["ok"])

    def test_toggle_blocks_token_and_push_then_restores(self):
        TeacherPushToken.objects.create(user=self.sana, token="t" * 40)
        r = self.jpost("api_teacher_teacher_toggle", self.a, args=[self.sana.pk])
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["teacher"]["is_active"])
        self.assertFalse(TeacherPushToken.objects.filter(user=self.sana).exists())
        self.assertEqual(self.jget("api_teacher_me", self.t).status_code, 403)       # token ab kaam nahi
        r = self.login("sana")
        self.assertEqual(r.status_code, 403)
        self.assertIn("band", r.json()["error"])
        self.assertTrue(self.jpost("api_teacher_teacher_toggle", self.a, args=[self.sana.pk]).json()["teacher"]["is_active"])
        self.assertEqual(self.jget("api_teacher_me", self.t).status_code, 200)

    def test_toggle_other_school_and_admin_are_404(self):
        self.assertEqual(self.jpost("api_teacher_teacher_toggle", self.b, args=[self.sana.pk]).status_code, 404)
        self.assertEqual(self.jpost("api_teacher_teacher_toggle", self.a, args=[self.ali.pk]).status_code, 404)
        self.sana.refresh_from_db()
        self.assertTrue(self.sana.is_active)


class SchoolTests(AccountBase):
    def test_everyone_can_read_school(self):
        r = self.jget("api_teacher_school", self.t)
        self.assertEqual(r.json()["school"]["name"], "School A")

    def test_teacher_cannot_edit(self):
        r = self.jpost("api_teacher_school", self.t, {"name": "Hacked"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(access.school_of(self.ali).name, "School A")

    def test_admin_edits_partial_and_keeps_own_name(self):
        User.objects.filter(pk=self.ali.pk).update(first_name="Ali Khan")
        r = self.jpost("api_teacher_school", self.a, {"name": "Al Noor", "address": "Lahore"})
        self.assertEqual(r.status_code, 200, r.content)
        s = r.json()["school"]
        self.assertEqual((s["name"], s["address"]), ("Al Noor", "Lahore"))
        r = self.jpost("api_teacher_school", self.a, {"phone": "0300"})
        s = r.json()["school"]
        self.assertEqual((s["name"], s["address"], s["phone"]), ("Al Noor", "Lahore", "0300"))
        self.ali.refresh_from_db()
        self.assertEqual(self.ali.first_name, "Ali Khan")          # naam nahi mita
        self.assertEqual(access.school_of(self.bilal).name, "School B")

    def test_empty_name_rejected(self):
        r = self.jpost("api_teacher_school", self.a, {"name": "  "})
        self.assertEqual(r.status_code, 400)

    def test_logo_upload_serve_and_clear(self):
        f = SimpleUploadedFile("logo.png", png(), content_type="image/png")
        r = self.client.post(reverse("api_teacher_school"), {"name": "School A", "logo": f}, **auth(self.a))
        self.assertEqual(r.status_code, 200, r.content)
        s = r.json()["school"]
        self.assertTrue(s["has_logo"])
        self.assertIn("/api/teacher/logo/?v=", s["logo_url"])
        old = s["logo_url"]
        self.assertEqual(self.client.get(reverse("api_teacher_logo"), **auth(self.t)).status_code, 200)   # teacher ko bhi
        self.assertEqual(self.client.get(reverse("api_teacher_logo"), **auth(self.b)).status_code, 404)   # School B ka nahi
        f2 = SimpleUploadedFile("logo2.png", png("blue"), content_type="image/png")
        r = self.client.post(reverse("api_teacher_school"), {"name": "School A", "logo": f2}, **auth(self.a))
        self.assertNotEqual(r.json()["school"]["logo_url"], old)       # cache todne ke liye naya ?v=
        r = self.jpost("api_teacher_school", self.a, {"clear_logo": True})
        self.assertFalse(r.json()["school"]["has_logo"])

    def test_bad_logo_rejected(self):
        f = SimpleUploadedFile("logo.png", b"not an image", content_type="image/png")
        r = self.client.post(reverse("api_teacher_school"), {"name": "School A", "logo": f}, **auth(self.a))
        self.assertEqual(r.status_code, 400)
        gif = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
               b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")      # asli GIF (Django format Pillow se pehchanta hai)
        f = SimpleUploadedFile("logo.gif", gif, content_type="image/gif")
        r = self.client.post(reverse("api_teacher_school"), {"name": "School A", "logo": f}, **auth(self.a))
        self.assertEqual(r.status_code, 400)
        self.assertFalse(access.school_of(self.ali).logo)

    def test_profile_name(self):
        r = self.jpost("api_teacher_profile", self.t, {"first_name": "  Sana Malik "})
        self.assertEqual(r.json()["me"]["name"], "Sana Malik")
        r = self.jpost("api_teacher_profile", self.t, {"first_name": "x" * 151})
        self.assertEqual(r.status_code, 400)


class PasswordTests(AccountBase):
    def change(self, token, old=PW, new=NEW_PW, **extra):
        return self.jpost("api_teacher_password", token, dict(old_password=old, new_password=new, **extra))

    def test_change_gives_new_token_and_kills_old(self):
        r = self.change(self.t)
        self.assertEqual(r.status_code, 200, r.content)
        new_token = r.json()["token"]
        self.assertEqual(self.jget("api_teacher_me", self.t).status_code, 401)       # purana token band
        self.assertEqual(self.jget("api_teacher_me", new_token).status_code, 200)
        self.assertEqual(self.login("sana").status_code, 401)
        self.assertEqual(self.login("sana", NEW_PW).status_code, 200)

    def test_clears_must_change_flag(self):
        self.jpost("api_teacher_teachers", self.a, {"username": "hina", "password": NEW_PW})
        tok = self.login("hina", NEW_PW).json()["token"]
        r = self.change(tok, old=NEW_PW, new="Fresh-Pass-4455")
        self.assertFalse(r.json()["me"]["must_change_password"])
        self.assertFalse(Profile.objects.get(user__username="hina").must_change_password)

    def test_validations(self):
        self.assertEqual(self.change(self.t, old="").status_code, 400)
        self.assertEqual(self.change(self.t, new=PW).status_code, 400)               # wahi password
        self.assertEqual(self.change(self.t, new="123").status_code, 400)           # kamzor
        self.assertEqual(self.change(self.t, new_password2="different").status_code, 400)
        self.assertEqual(self.login("sana").status_code, 200)                        # kuch nahi badla

    def test_wrong_old_password_locks_after_five(self):
        for _ in range(4):
            self.assertEqual(self.change(self.t, old="wrong-pass-1").status_code, 400)
        r = self.change(self.t, old="wrong-pass-1")
        self.assertEqual(r.status_code, 429)
        self.assertEqual(self.change(self.t).status_code, 429)                       # ab sahi par bhi lock
        self.assertEqual(self.login("sana").status_code, 200)                        # login alag key hai


class DeleteAccountTests(AccountBase):
    def delete(self, token, password=PW, confirm=True):
        return self.jpost("api_teacher_delete_account", token, {"password": password, "confirm": confirm})

    def make_content(self, owner, title="Bio"):
        sub = Subject.objects.create(owner=owner, name=f"S-{title}")
        path = default_storage.save("books/t13.pdf", ContentFile(pdf_bytes()))
        book = Book.objects.create(owner=owner, subject=sub, title=title, file=path, page_count=3)
        q = Question.objects.create(owner=owner, subject=sub, book=book, qtype="SHORT", text="Q?", marks=2)
        return book, q

    def test_needs_confirm_and_password(self):
        self.assertEqual(self.delete(self.t, confirm=False).status_code, 400)
        r = self.delete(self.t, password="wrong-pass-1")
        self.assertEqual(r.status_code, 400)
        self.sana.refresh_from_db()
        self.assertTrue(self.sana.is_active)

    def test_teacher_account_wiped_school_data_stays(self):
        book, q = self.make_content(self.sana)
        TeacherPushToken.objects.create(user=self.sana, token="t" * 40)
        r = self.delete(self.t)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["deleted"], "account")
        self.sana.refresh_from_db()
        self.assertEqual((self.sana.username, self.sana.first_name, self.sana.is_active),
                         (f"deleted-{self.sana.pk}", "", False))
        self.assertFalse(self.sana.has_usable_password())
        self.assertEqual(self.login("sana", PW).status_code, 401)
        self.assertEqual(self.jget("api_teacher_me", self.t).status_code, 401)       # token band
        self.assertFalse(TeacherPushToken.objects.filter(user=self.sana).exists())
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())                    # school ka saajha data bacha
        self.assertTrue(Question.objects.filter(pk=q.pk).exists())
        names = [t["username"] for t in self.jget("api_teacher_teachers", self.a).json()["teachers"]]
        self.assertEqual(names, ["ali"])                                             # list mein nahi
        self.assertEqual(self.login("ali").status_code, 200)

    def test_active_job_blocks(self):
        book, _ = self.make_content(self.sana)
        GenerationJob.objects.create(owner=self.sana, book=book, status=GenerationJob.QUEUED)
        r = self.delete(self.t)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["code"], "active_jobs")
        self.sana.refresh_from_db()
        self.assertTrue(self.sana.is_active)

    def test_only_admin_deletes_whole_school_only_that_school(self):
        book, q = self.make_content(self.ali, "A-book")
        tbook, _ = self.make_content(self.sana, "T-book")
        bbook, bq = self.make_content(self.bilal, "B-book")
        files = [book.file.name, tbook.file.name]
        school_id = access.school_of(self.ali).pk
        r = self.delete(self.a)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["deleted"], "school")
        self.assertFalse(School.objects.filter(pk=school_id).exists())
        self.assertFalse(User.objects.filter(username__in=["ali", "sana"]).exists())
        self.assertFalse(Book.objects.filter(pk__in=[book.pk, tbook.pk]).exists())
        self.assertFalse(Question.objects.filter(pk=q.pk).exists())
        for name in files:
            self.assertFalse(default_storage.exists(name))
        # School B bilkul salamat
        self.assertTrue(User.objects.filter(username="bilal").exists())
        self.assertTrue(Book.objects.filter(pk=bbook.pk).exists())
        self.assertTrue(default_storage.exists(bbook.file.name))
        self.assertTrue(Question.objects.filter(pk=bq.pk).exists())
        self.assertEqual(self.jget("api_teacher_me", self.b).status_code, 200)

    def test_admin_with_co_admin_only_wipes_self(self):
        co = User.objects.create_user("coadmin", password=PW)
        Profile.objects.update_or_create(user=co, defaults={"school": access.school_of(self.ali), "role": Profile.ADMIN})
        book, _ = self.make_content(self.ali)
        r = self.delete(self.a)
        self.assertEqual(r.json()["deleted"], "account")
        self.assertTrue(School.objects.filter(pk=access.school_of(co).pk).exists())
        self.assertTrue(Book.objects.filter(pk=book.pk).exists())
        self.assertTrue(User.objects.filter(username="sana").exists())

    def test_active_job_in_school_blocks_admin_delete(self):
        book, _ = self.make_content(self.sana)
        GenerationJob.objects.create(owner=self.sana, book=book, status=GenerationJob.QUEUED)
        self.assertEqual(self.delete(self.a).status_code, 409)
        self.assertTrue(User.objects.filter(username="ali").exists())
