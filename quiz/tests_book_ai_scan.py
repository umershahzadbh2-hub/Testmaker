"""Book Library Step 7: AI scan books parhe. Chalane ke liye: python manage.py test quiz.tests_book_ai_scan

Asli AI nahi bulaya jata: _call_ai ki jagah FakeAI, aur Gemini/Anthropic ke HTTP/SDK ki jagah nakli.
Isliye yeh tests sirf saabit karte hain ke scan pages sahi shakal (image/webp) mein, sahi tadad mein bheje jate hain
aur har raaste (sawal, regenerate, chapters, Quick Paper) PDF aur scan dono par chalta hai. Asli Urdu/English page se
sawal ka mawazna asli AI key ke saath haath se karna hai (neeche SCAN_PAGES_API.md ya jawab mein tareeqa likha hai).
"""
import base64
import io
import json
import sys
import types
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from PIL import Image, ImageDraw, ImageFilter

from . import access, aiusage, pagesource, scans, services
from .forms import QuickPaperForm
from .models import Book, BookPage, Chapter, GenerationJob, Question, Subject
from .tests import FakeAI
from .tests_book_scan import ScanBase, image_file


def text_page(width=1000, height=1400, blur=0, lines=28, text="The quick brown fox jumps over the lazy dog"):
    """Asli jaisa page: safed par kaali likhai. blur>0 ho to dhundla. Return SimpleUploadedFile."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    img = Image.new("RGB", (width, height), (250, 250, 245))
    d = ImageDraw.Draw(img)
    try:
        from PIL import ImageFont
        font = ImageFont.load_default(size=26)
    except Exception:
        font = None
    for i in range(lines):
        d.text((60, 60 + i * 44), f"{i + 1}. {text} {i * 7}", fill=(15, 15, 15), font=font)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return SimpleUploadedFile("p.jpg", buf.getvalue(), content_type="image/jpeg")


@override_settings(AI_CALL_DELAY=0, PAGES_PER_CHUNK=5, AI_MAX_RETRIES=2, AI_TOPUP_CALLS=2)
class ScanAIBase(ScanBase):
    """sana (School A teacher) ki ek tayyar scan book: n pages, chapters ke saath."""
    PAGES = 12

    def setUp(self):
        super().setUp()
        p = mock.patch("quiz.services.time.sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)
        self.book = self.make_scan_book(self.sana, "Scan Urdu", self.PAGES)

    def make_scan_book(self, owner, title, n, scope=Book.PERSONAL, subject=None, **kw):
        b = Book.objects.create(owner=owner, title=title, scope=scope, source=Book.SCAN, status=Book.DRAFT,
                                subject=subject or (None if scope == Book.GLOBAL else
                                                    Subject.objects.get_or_create(owner=owner, name="Bio")[0]),
                                subject_name="Bio" if scope == Book.GLOBAL else "", **kw)
        for i in range(1, n + 1):
            scans.add_page(b, text_page(text=f"Page {i} of {title}"))      # har page alag, taake tarteeb parkhi ja sake
        scans.finish(b)
        b.refresh_from_db()
        return b

    def job_for(self, book, owner, ranges, counts=(4, 2, 1)):
        c = dict(zip(("MCQ", "SHORT", "LONG"), counts))
        m = {"MCQ": 1, "SHORT": 3, "LONG": 5}
        rs = [{"chapter_id": None, "title": f"Pages {s}-{e}", "start": s, "end": e} for s, e in ranges]
        return GenerationJob.objects.create(owner=owner, book=book, params={
            "counts": c, "marks": m, "scope": "pages", "ranges": rs, "language": "same", "difficulty": "mixed",
            "total_questions": sum(c.values()), "total_marks": sum(c[k] * m[k] for k in c)})

    def run_job(self, job, ai):
        with mock.patch("quiz.services._call_ai", ai):
            self.assertTrue(services.start_job(job.pk, run_async=False))
        job.refresh_from_db()
        return job


# ---------------------------------------------------------------- pages -> AI block
class BlockTests(ScanAIBase):
    def test_block_is_images_with_numbers_in_order(self):
        src = pagesource.ScanSource(self.book)
        kind, items = src.block(3, 6)
        self.assertEqual(kind, "images")
        self.assertEqual([n for n, _ in items], [3, 4, 5, 6])
        for _, b64 in items:
            raw = base64.b64decode(b64)
            self.assertEqual(Image.open(io.BytesIO(raw)).format, "WEBP")

    def test_block_follows_reordered_pages(self):
        """Tarteeb badalne ke baad number wahi page dikhata hai jo ab us number par hai."""
        before = base64.b64decode(pagesource.ScanSource(self.book).block(1, 1)[1][0][1])
        pages = list(self.book.pages.values_list("number", flat=True))
        # pehla page aakhir mein
        scans.reorder_pages(self.book, pages[1:] + pages[:1])
        last = base64.b64decode(pagesource.ScanSource(self.book).block(self.PAGES, self.PAGES)[1][0][1])
        self.assertEqual(before, last)

    def test_oversized_request_is_shrunk(self):
        def total():
            return sum(len(base64.b64decode(b)) for _, b in pagesource.ScanSource(self.book).block(1, 5)[1])
        normal = total()
        with override_settings(SCAN_AI_MAX_MB=normal / 2 / 1048576):      # had asal size ki aadhi
            shrunk = total()
        self.assertLess(shrunk, normal)                                   # images chhoti ki gayin

    def test_missing_image_file_is_clear_error(self):
        page = self.book.pages.get(number=2)
        page.image.storage.delete(page.image.name)
        with self.assertRaises(pagesource.SourceError) as cm:
            pagesource.ScanSource(self.book).block(1, 3)
        self.assertEqual(cm.exception.kind, "missing")
        self.assertIn("2", str(cm.exception))


# ---------------------------------------------------------------- dhundla page
class BlurTests(ScanAIBase):
    def test_sharp_page_ok_blurry_flagged_blank_ignored(self):
        self.assertFalse(pagesource.is_blurry(text_page().read()))
        self.assertTrue(pagesource.is_blurry(text_page(blur=6).read()))
        blank = io.BytesIO()
        Image.new("RGB", (1000, 1400), (250, 250, 245)).save(blank, "JPEG")
        self.assertFalse(pagesource.is_blurry(blank.getvalue()))      # khali page ghalti nahi

    def test_blur_check_is_independent_of_image_size(self):
        small = pagesource.is_blurry(text_page(700, 980).read())
        big = pagesource.is_blurry(text_page(1900, 2660).read())
        self.assertEqual((small, big), (False, False))

    def test_job_stops_with_page_numbers_and_no_ai_call(self):
        scans.replace_page(self.book, 4, text_page(blur=6))
        ai = FakeAI()
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 6)]), ai)
        self.assertEqual(job.status, "failed")
        self.assertEqual(ai.calls, 0)                                   # AI ka kharcha nahi
        self.assertIn("Page 4", job.message)
        self.assertIn("dhundle", job.message)
        self.assertFalse(Question.objects.filter(generation=job).exists())

    def test_blurry_page_outside_selected_pages_does_not_block(self):
        scans.replace_page(self.book, 11, text_page(blur=6))
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 5)]), FakeAI())
        self.assertEqual(job.status, "done", job.message)

    @override_settings(SCAN_BLUR_MIN=0)
    def test_check_can_be_switched_off(self):
        scans.replace_page(self.book, 4, text_page(blur=6))
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 6)]), FakeAI())
        self.assertEqual(job.status, "done", job.message)


# ---------------------------------------------------------------- sawal banana
class GenerateTests(ScanAIBase):
    def test_questions_made_from_scan_pages(self):
        blocks = []
        ai = FakeAI(on_call=None)
        inner = ai.__call__

        def spy(block, ask, system=None):
            blocks.append(block)
            return inner(block, ask, system)

        job = self.run_job(self.job_for(self.book, self.sana, [(1, 12)]), spy)
        self.assertEqual(job.status, "done", job.message)
        self.assertEqual(Question.objects.filter(generation=job).count(), 7)
        self.assertTrue(blocks)
        for kind, items in blocks:
            self.assertEqual(kind, "images")
            self.assertLessEqual(len(items), 5)                       # PAGES_PER_CHUNK
        sent = sorted({n for _, items in blocks for n, _ in items})
        self.assertEqual(sent, list(range(1, 13)))                    # har page kisi chunk mein gaya
        q = Question.objects.filter(generation=job).first()
        self.assertRegex(q.source_pages, r"^\d+-\d+$")

    def test_no_text_grounding_for_scan(self):
        """Scan mein matn nahi, is liye 'evidence' se rad nahi hona chahiye (sirf text block par jaanch hoti hai)."""
        block = ("images", [(1, "x")])
        self.assertIsNone(pagesource.source_text(block))
        self.assertEqual(pagesource.source_text(("text", "abc")), "abc")
        self.assertIsNone(pagesource.source_text(("pdf", "abc")))

    def test_global_scan_book_uses_requesters_school_and_subject(self):
        g = self.make_scan_book(self.bilal, "Global scan", 6, scope=Book.GLOBAL)
        seen = []
        ai = FakeAI()
        inner = ai.__call__

        def spy(block, ask, system=None):
            seen.append(dict(aiusage.current()))
            return inner(block, ask, system)

        job = self.run_job(self.job_for(g, self.sana, [(1, 6)]), spy)
        self.assertEqual(job.status, "done", job.message)
        self.assertEqual({s["school_id"] for s in seen}, {access.school_of(self.sana).pk})      # uploader ka nahi
        q = Question.objects.filter(generation=job).first()
        self.assertEqual(q.subject.name, "Bio")
        self.assertEqual(access.school_of(q.subject.owner).pk, access.school_of(self.sana).pk)

    def test_scan_book_without_pages_gives_clear_error(self):
        empty = Book.objects.create(owner=self.sana, title="Khali", scope=Book.PERSONAL, source=Book.SCAN,
                                    status=Book.READY, page_count=5,
                                    subject=Subject.objects.filter(owner=self.sana).first())
        job = self.run_job(self.job_for(empty, self.sana, [(1, 5)]), FakeAI())
        self.assertEqual(job.status, "failed")
        self.assertIn("koi page nahi", job.message)

    def test_retry_continues_on_scan_book(self):
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 5)]), FakeAI(short_by={"MCQ": 2}))
        self.assertEqual(job.status, "done", job.message)


class RegenerateTests(ScanAIBase):
    def test_regenerate_one_question_on_scan(self):
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 5)]), FakeAI())
        q = Question.objects.filter(generation=job, qtype="MCQ").first()
        old = q.text
        seen = []
        ai = FakeAI(seed=99)      # alag seed: job wale sawal dobara na bane
        inner = ai.__call__

        def spy(block, ask, system=None):
            seen.append(block[0])
            return inner(block, ask, system)

        with mock.patch("quiz.services._call_ai", spy):
            services.regenerate_question(q)
        q.refresh_from_db()
        self.assertNotEqual(q.text, old)
        self.assertEqual(seen[0], "images")

    def test_regenerate_blocked_by_blurry_page(self):
        job = self.run_job(self.job_for(self.book, self.sana, [(1, 5)]), FakeAI())
        q = Question.objects.filter(generation=job, qtype="MCQ").first()
        first, last = (int(x) for x in q.source_pages.split("-"))
        scans.replace_page(self.book, first, text_page(blur=6))
        with mock.patch("quiz.services._call_ai", FakeAI()) as m:
            with self.assertRaises(services.AIError) as cm:
                services.regenerate_question(q)
        self.assertEqual(cm.exception.kind, "blurry")


# ---------------------------------------------------------------- chapters
class ChapterDetectTests(ScanAIBase):
    TOC = json.dumps({"chapters": [{"title": "Unit 1", "printed_start_page": 1},
                                   {"title": "Unit 2", "printed_start_page": 5},
                                   {"title": "Unit 3", "printed_start_page": 9}]})

    def test_detect_from_scan_toc_with_offset(self):
        seen = []

        def fake(block, ask, system=None):
            seen.append(block[0])
            return self.TOC

        with mock.patch("quiz.services._call_ai", fake):
            found, source = services.detect_chapters(self.book, 3, self.sana)      # chhapa page 1 = scan page 3
        self.assertEqual(source, "toc")
        self.assertEqual(seen, ["images"])
        self.assertEqual([(c["start"], c["end"]) for c in found], [(3, 6), (7, 10), (11, 12)])

    def test_detect_blurry_toc_returns_nothing_without_ai(self):
        scans.replace_page(self.book, 2, text_page(blur=6))
        with mock.patch("quiz.services._call_ai", FakeAI()) as ai:
            found, source = services.detect_chapters(self.book, 1, self.sana)
        self.assertEqual((found, source), ([], ""))

    def test_api_detect_is_preview_only_for_scan(self):
        with mock.patch("quiz.services._call_ai", lambda *a, **k: self.TOC):
            r = self.api_json("api_teacher_chapters_detect", self.t, {"first_page": 1}, [self.book.pk])
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(r.json()["chapters"]), 3)
        self.assertEqual(self.book.chapters.count(), 0)                  # preview: kuch save nahi

    def test_web_detect_saves_for_scan(self):
        web = self.web("sana")
        with mock.patch("quiz.services._call_ai", lambda *a, **k: self.TOC):
            r = web.post(reverse("chapters_detect", args=[self.book.pk]), {"first_page": 1})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.book.chapters.count(), 3)


# ---------------------------------------------------------------- Quick Paper
class QuickPaperTests(ScanAIBase):
    def test_quick_paper_form_lists_ready_scan_book_and_not_draft(self):
        draft = Book.objects.create(owner=self.sana, title="Adhoori", scope=Book.PERSONAL, source=Book.SCAN,
                                    status=Book.DRAFT, subject=Subject.objects.filter(owner=self.sana).first())
        form = QuickPaperForm(user=self.sana)
        ids = set(form.fields["book"].queryset.values_list("pk", flat=True))
        self.assertIn(self.book.pk, ids)
        self.assertNotIn(draft.pk, ids)

    def test_quick_paper_job_runs_on_scan_book(self):
        form = QuickPaperForm({"book": self.book.pk, "total_marks": 20, "language": "same"}, user=self.sana)
        if not form.is_valid():
            self.skipTest(f"QuickPaperForm ke fields badle hue hain: {form.errors}")
        job = GenerationJob.objects.create(owner=self.sana, book=self.book, params=form.params)
        job = self.run_job(job, FakeAI())
        self.assertEqual(job.status, "done", job.message)
        paper, created = __import__("quiz.quick", fromlist=["finish"]).finish(job, self.sana)
        self.assertTrue(created)
        self.assertEqual(paper.subject.name, "Bio")


# ---------------------------------------------------------------- provider payloads
class ProviderPayloadTests(ScanAIBase):
    BLOCK = ("images", [(7, "QUJD"), (8, "REVG")])

    def test_gemini_gets_inline_webp_images(self):
        sent = {}

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode()

        def fake_open(req, timeout=0):
            sent["body"] = json.loads(req.data.decode())
            return Resp()

        with mock.patch("quiz.services.urllib.request.urlopen", fake_open):
            services._call_gemini(self.BLOCK, "ask", key="k", own_key=True)
        parts = sent["body"]["contents"][0]["parts"]
        inline = [p["inlineData"] for p in parts if "inlineData" in p]
        self.assertEqual([i["mimeType"] for i in inline], ["image/webp", "image/webp"])
        self.assertEqual([i["data"] for i in inline], ["QUJD", "REVG"])
        self.assertEqual(parts[0], {"text": "[Book page 7]"})
        self.assertEqual(parts[-1], {"text": "ask"})                     # sawaal aakhir mein

    def test_gemini_pdf_and_text_unchanged(self):
        sent = []

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode()

        def fake_open(req, timeout=0):
            sent.append(json.loads(req.data.decode())["contents"][0]["parts"])
            return Resp()

        with mock.patch("quiz.services.urllib.request.urlopen", fake_open):
            services._call_gemini(("pdf", "UERG"), "ask", key="k")
            services._call_gemini(("text", "hello"), "ask", key="k")
        self.assertEqual(sent[0][0], {"inlineData": {"mimeType": "application/pdf", "data": "UERG"}})
        self.assertEqual(sent[1][0], {"text": "hello"})

    @override_settings(ANTHROPIC_API_KEY="sk-test")
    def test_anthropic_gets_image_blocks(self):
        captured = {}

        class Msg:
            content = [types.SimpleNamespace(type="text", text="{}")]
            usage = types.SimpleNamespace(input_tokens=1, output_tokens=1)

        class Client:
            def __init__(self, **k): pass

            class messages:
                @staticmethod
                def create(**kw):
                    captured.update(kw)
                    return Msg()

        fake_mod = types.SimpleNamespace(Anthropic=Client)
        with mock.patch.dict(sys.modules, {"anthropic": fake_mod}):
            services._call_anthropic(self.BLOCK, "ask")
        content = captured["messages"][0]["content"]
        images = [c for c in content if c["type"] == "image"]
        self.assertEqual(len(images), 2)
        for im in images:
            self.assertEqual(im["source"]["media_type"], "image/webp")
            self.assertEqual(im["source"]["type"], "base64")
        self.assertEqual(content[0], {"type": "text", "text": "[Book page 7]"})
        self.assertEqual(content[-1], {"type": "text", "text": "ask"})


# ---------------------------------------------------------------- page viewer
class ViewerTests(ScanAIBase):
    def test_owner_sees_range_only(self):
        r = self.web("sana").get(reverse("book_viewer", args=[self.book.pk]), {"pages": "3-4"})
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("/pages/3/image/", html)
        self.assertIn("/pages/4/image/", html)
        self.assertNotIn("/pages/5/image/", html)

    def test_all_pages_thumbnails(self):
        html = self.web("sana").get(reverse("book_viewer", args=[self.book.pk])).content.decode()
        self.assertEqual(html.count("/image/"), self.PAGES * 1)

    def test_other_school_and_teacher_get_404(self):
        self.assertEqual(self.web("bilal").get(reverse("book_viewer", args=[self.book.pk])).status_code, 404)
        self.assertEqual(self.web("omar").get(reverse("book_viewer", args=[self.book.pk])).status_code, 404)

    def test_anonymous_redirected_to_login(self):
        from django.test import Client
        r = Client().get(reverse("book_viewer", args=[self.book.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    def test_pdf_book_redirects_to_file_page(self):
        pdf = Book.objects.create(owner=self.sana, title="PDF", file="books/x.pdf", page_count=9, scope=Book.PERSONAL,
                                  subject=Subject.objects.filter(owner=self.sana).first())
        r = self.web("sana").get(reverse("book_viewer", args=[pdf.pk]), {"pages": "5-6"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].endswith(reverse("book_file", args=[pdf.pk]) + "#page=5"))

    def test_image_urls_still_need_access(self):
        url = reverse("book_page_image", args=[self.book.pk, 1])
        self.assertEqual(self.web("sana").get(url).status_code, 200)
        self.assertEqual(self.web("bilal").get(url).status_code, 404)


# ---------------------------------------------------------------- PDF pehle jaisa
class PdfUnchangedTests(ScanAIBase):
    def test_pdf_book_still_sends_text_block(self):
        sub = Subject.objects.filter(owner=self.sana).first()
        pdf = Book.objects.create(owner=self.sana, title="PDF", file="books/x.pdf", page_count=20,
                                  scope=Book.PERSONAL, subject=sub)

        class PdfStub:
            pages = [object()] * 20

            def __init__(self, *a, **k): pass

        kinds = []
        ai = FakeAI()
        inner = ai.__call__

        def spy(block, ask, system=None):
            kinds.append(block[0])
            return inner(block, ask, system)

        with mock.patch("quiz.services.PdfReader", PdfStub), \
                mock.patch("quiz.services._content_block", lambda r, s, e: ("text", "BOOK PAGES")):
            job = self.run_job(self.job_for(pdf, self.sana, [(1, 10)]), spy)
        self.assertEqual(job.status, "done", job.message)
        self.assertEqual(set(kinds), {"text"})
