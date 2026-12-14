"""Step 7 ka Django-free test: dhundla page ki jaanch, scan block, Gemini/Anthropic payload.

Chalane ke liye (project ki jar se):  python scripts/test_step7_core.py
Django install hona zaroori nahi: django ke hisse nakli (stub) bana kar services.py aur pagesource.py import hote hain.
Pillow aur pypdf chahiye. Yeh Django ke asli tests (quiz/tests_book_ai_scan.py) ki jagah nahi, un se pehle ka tez check hai.
"""
import base64, io, json, os, sys, types, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def install_stubs():
    class Settings:
        SCAN_BLUR_MIN = 300.0
        SCAN_AI_MAX_MB = 6
        SCAN_MAX_SIDE = 2000
        SCAN_WEBP_QUALITY = 75
        SCAN_MAX_PAGE_MB = 10
        PAGES_PER_CHUNK = 5
        ANTHROPIC_API_KEY = "sk-test"
        ANTHROPIC_MODEL = "claude-test"
        GEMINI_API_KEY = "g"
        GEMINI_MODEL = "gemini-test"
        AI_PROVIDER = "gemini"

    st = Settings()
    m = mock.MagicMock
    conf = types.ModuleType("django.conf"); conf.settings = st
    d = types.ModuleType("django")
    for name in ("django.db", "django.utils", "django.utils.timezone", "django.core", "django.core.files",
                 "django.core.files.base", "django.core.exceptions", "django.db.models", "django.contrib",
                 "django.contrib.auth", "django.http", "django.urls"):
        sys.modules.setdefault(name, m())
    sys.modules["django"], sys.modules["django.conf"] = d, conf
    # quiz package ko khali shell ke taur par (quiz/__init__.py Django nahi chahta, phir bhi hifazat)
    pkg = types.ModuleType("quiz"); pkg.__path__ = [os.path.join(ROOT, "quiz")]
    sys.modules["quiz"] = pkg
    return st


SETTINGS = install_stubs()
from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402

aiusage_stub = types.ModuleType("quiz.aiusage")
aiusage_stub.record = lambda *a, **k: None
aiusage_stub.current = lambda: {}
aiusage_stub.context = mock.MagicMock()
sys.modules["quiz.aiusage"] = aiusage_stub
access_stub = types.ModuleType("quiz.access")
access_stub.school_of = lambda user: types.SimpleNamespace(pk=1)
sys.modules["quiz.access"] = access_stub

from quiz import pagesource  # noqa: E402
from quiz import services    # noqa: E402

URDU_FONT = os.path.join(ROOT, "webfonts", "JameelNooriNastaleeq.ttf")
URDU_LINES = ["پاکستان ایک اسلامی جمہوریہ ہے", "قائداعظم محمد علی جناح بانیٔ پاکستان تھے", "علامہ اقبال نے پاکستان کا خواب دیکھا"]


def page_img(width=1000, height=1400, lang="en", blur=0, rotate=0, shadow=False, size=26, lines=26):
    img = Image.new("RGB", (width, height), (248, 246, 238))
    d = ImageDraw.Draw(img)
    if lang == "ur":
        font = ImageFont.truetype(URDU_FONT, size + 14)
        for i in range(lines):
            d.text((width - 60, 70 + i * 54), URDU_LINES[i % 3], fill=(20, 20, 20), font=font, anchor="ra", direction="rtl")
    else:
        font = ImageFont.load_default(size=size)
        for i in range(lines):
            d.text((60, 60 + i * 44), f"{i + 1}. Plants take in carbon dioxide and release oxygen during day {i}", fill=(15, 15, 15), font=font)
    if shadow:                                   # phone ki roshni ka asar
        grad = Image.linear_gradient("L").resize((width, height))
        img = Image.composite(Image.new("RGB", (width, height), (120, 118, 110)), img, grad.point(lambda v: v // 2))
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=(230, 230, 230))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    return img


def jpeg(img, q=85):
    b = io.BytesIO(); img.save(b, "JPEG", quality=q); return b.getvalue()


def webp(img, q=75):
    b = io.BytesIO(); img.save(b, "WEBP", quality=q, method=4); return b.getvalue()


class BlurCheck(unittest.TestCase):
    def test_sharp_english_and_urdu_pass(self):
        for lang in ("en", "ur"):
            for size in ((700, 980), (1000, 1400), (1500, 2100)):
                data = webp(page_img(*size, lang=lang))
                s, c = pagesource.sharpness(data)
                self.assertFalse(pagesource.is_blurry(data), (lang, size, s, c))

    def test_sparse_pages_pass(self):
        for lang in ("en", "ur"):
            for lines in (2, 4):
                data = webp(page_img(lang=lang, lines=lines))
                self.assertFalse(pagesource.is_blurry(data), (lang, lines, pagesource.sharpness(data)))

    def test_slightly_soft_page_still_readable(self):
        for lang in ("en", "ur"):
            data = webp(page_img(lang=lang, blur=1))
            self.assertFalse(pagesource.is_blurry(data), (lang, pagesource.sharpness(data)))

    def test_phone_like_pages_pass(self):
        for lang in ("en", "ur"):
            data = webp(page_img(lang=lang, rotate=2, shadow=True), 75)
            s, c = pagesource.sharpness(data)
            self.assertFalse(pagesource.is_blurry(data), (lang, s, c))

    def test_blurry_pages_fail(self):
        for lang in ("en", "ur"):
            for blur in (2, 4, 6, 9):
                data = webp(page_img(lang=lang, blur=blur))
                s, c = pagesource.sharpness(data)
                self.assertTrue(pagesource.is_blurry(data), (lang, blur, s, c))
            sparse = webp(page_img(lang=lang, lines=4, blur=3))          # kam likhai wala dhundla page bhi pakda jaye
            self.assertTrue(pagesource.is_blurry(sparse), (lang, pagesource.sharpness(sparse)))

    def test_blank_page_is_not_error(self):
        data = webp(Image.new("RGB", (1000, 1400), (248, 246, 238)))
        self.assertFalse(pagesource.is_blurry(data))

    def test_switch_off(self):
        SETTINGS.SCAN_BLUR_MIN = 0
        try:
            self.assertFalse(pagesource.is_blurry(webp(page_img(blur=9))))
        finally:
            SETTINGS.SCAN_BLUR_MIN = 300.0

    def test_message_lists_pages(self):
        m = pagesource.blurry_message([4, 2, 4])
        self.assertIn("Page 2, 4 ", m)
        many = pagesource.blurry_message(list(range(1, 30)))
        self.assertIn("aur 17 aur", many)


class FakeFile:
    def __init__(self, data): self.data = data
    def open(self, mode="rb"): return io.BytesIO(self.data)


class FakePage:
    def __init__(self, number, data): self.number, self.image = number, FakeFile(data)


class FakeBook:
    SCAN, PDF = "scan", "pdf"
    source = "scan"

    def __init__(self, datas):
        pages = [FakePage(i, d) for i, d in enumerate(datas, 1)]
        self.pages = types.SimpleNamespace(all=lambda: pages, exists=lambda: bool(pages))


class ScanSourceTests(unittest.TestCase):
    def book(self, n=8, **kw):
        return FakeBook([webp(page_img(lang="ur" if i % 2 else "en")) for i in range(n)])

    def test_block_is_ordered_webp_images(self):
        src = pagesource.ScanSource(self.book())
        kind, items = src.block(2, 6)
        self.assertEqual(kind, "images")
        self.assertEqual([n for n, _ in items], [2, 3, 4, 5, 6])
        for _, b64 in items:
            self.assertEqual(Image.open(io.BytesIO(base64.b64decode(b64))).format, "WEBP")

    def test_blurry_page_raises_with_number(self):
        datas = [webp(page_img()) for _ in range(6)]
        datas[3] = webp(page_img(blur=7))
        src = pagesource.ScanSource(FakeBook(datas))
        with self.assertRaises(pagesource.SourceError) as cm:
            src.block(1, 5)
        self.assertEqual((cm.exception.kind, cm.exception.pages), ("blurry", [4]))
        self.assertIn("Page 4", str(cm.exception))
        src.block(5, 6)                                   # doosre pages theek
        with self.assertRaises(pagesource.SourceError):
            src.check([{"start": 1, "end": 6}])
        src.check([{"start": 5, "end": 6}])

    def test_missing_image(self):
        b = self.book(3)
        pages = b.pages.all()
        pages[1].image = types.SimpleNamespace(open=lambda mode="rb": (_ for _ in ()).throw(FileNotFoundError()))
        with self.assertRaises(pagesource.SourceError) as cm:
            pagesource.ScanSource(b).block(1, 3)
        self.assertEqual(cm.exception.kind, "missing")
        self.assertIn("Page 2", str(cm.exception))

    def test_oversized_request_is_shrunk(self):
        datas = [webp(Image.effect_noise((2000, 2800), 60).convert("RGB")) for _ in range(5)]
        src = pagesource.ScanSource(FakeBook(datas))
        SETTINGS.SCAN_BLUR_MIN = 0
        try:
            normal = sum(len(base64.b64decode(b)) for _, b in src.block(1, 5)[1])
            SETTINGS.SCAN_AI_MAX_MB = normal / 2 / 1048576
            shrunk = sum(len(base64.b64decode(b)) for _, b in pagesource.ScanSource(FakeBook(datas)).block(1, 5)[1])
        finally:
            SETTINGS.SCAN_BLUR_MIN, SETTINGS.SCAN_AI_MAX_MB = 300.0, 6
        self.assertLess(shrunk, normal)

    def test_source_text(self):
        self.assertIsNone(pagesource.source_text(("images", [(1, "x")])))
        self.assertIsNone(pagesource.source_text(("pdf", "x")))
        self.assertEqual(pagesource.source_text(("text", "abc")), "abc")


class ServicesHelpers(unittest.TestCase):
    def test_source_call_maps_errors(self):
        def blurry(): raise pagesource.SourceError("Page 3 dhundle", kind="blurry", pages=[3])
        def missing(): raise pagesource.SourceError("Page 2 nahi mila", kind="missing", pages=[2])
        with self.assertRaises(services.AIError) as cm:
            services._source_call(blurry)
        self.assertEqual((cm.exception.kind, cm.exception.retryable), ("blurry", False))
        with self.assertRaises(services.AIError) as cm:
            services._source_call(missing)
        self.assertEqual(cm.exception.kind, "scan_missing")
        self.assertEqual(services._source_call(lambda x: x + 1, 1), 2)

    def test_open_source_scan_and_empty(self):
        b = FakeBook([webp(page_img())])
        self.assertEqual(services._open_source(b).kind, "scan")
        with self.assertRaises(services.AIError):
            services._open_source(FakeBook([]))

    def test_open_source_pdf_uses_pdfreader_and_content_block(self):
        class Rd:
            pages = [object()] * 30
            def __init__(self, path): self.path = path
        book = types.SimpleNamespace(source="pdf", SCAN="scan", file=types.SimpleNamespace(path="/x.pdf"))
        with mock.patch.object(services, "PdfReader", Rd), \
                mock.patch.object(services, "_content_block", lambda r, s, e: ("text", f"{s}-{e}")):
            src = services._open_source(book)
            self.assertEqual((src.kind, src.page_count), ("pdf", 30))
            self.assertEqual(src.block(3, 7), ("text", "3-7"))
            self.assertEqual(src.toc_block(30), ("text", "1-10"))
            self.assertIsNone(src.check([{"start": 1, "end": 30}]))

    def test_ai_help_has_new_kinds(self):
        for k in ("blurry", "scan_missing"):
            self.assertIn(k, services.AI_HELP)
            self.assertEqual(len(services.AI_HELP[k]), 3)


class ProviderPayloads(unittest.TestCase):
    BLOCK = ("images", [(7, "QUJD"), (8, "REVG")])

    def gemini(self, block):
        sent = {}
        class Resp:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return json.dumps({"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}).encode()
        def fake_open(req, timeout=0):
            sent["body"] = json.loads(req.data.decode()); return Resp()
        with mock.patch.object(services.urllib.request, "urlopen", fake_open):
            services._call_gemini(block, "ask", key="k", own_key=True)
        return sent["body"]["contents"][0]["parts"]

    def test_gemini_images(self):
        parts = self.gemini(self.BLOCK)
        inline = [p["inlineData"] for p in parts if "inlineData" in p]
        self.assertEqual([i["mimeType"] for i in inline], ["image/webp"] * 2)
        self.assertEqual([i["data"] for i in inline], ["QUJD", "REVG"])
        self.assertEqual(parts[0], {"text": "[Book page 7]"})
        self.assertEqual(parts[-1], {"text": "ask"})

    def test_gemini_pdf_and_text_unchanged(self):
        self.assertEqual(self.gemini(("pdf", "UERG"))[0], {"inlineData": {"mimeType": "application/pdf", "data": "UERG"}})
        self.assertEqual(self.gemini(("text", "hello"))[0], {"text": "hello"})

    def anthropic(self, block):
        cap = {}
        class Msg:
            content = [types.SimpleNamespace(type="text", text="{}")]
            usage = types.SimpleNamespace(input_tokens=1, output_tokens=1)
        class Client:
            def __init__(self, **k): pass
            class messages:
                @staticmethod
                def create(**kw): cap.update(kw); return Msg()
        with mock.patch.dict(sys.modules, {"anthropic": types.SimpleNamespace(Anthropic=Client)}):
            services._call_anthropic(block, "ask")
        return cap["messages"][0]["content"]

    def test_anthropic_images(self):
        c = self.anthropic(self.BLOCK)
        imgs = [x for x in c if x["type"] == "image"]
        self.assertEqual(len(imgs), 2)
        self.assertTrue(all(i["source"] == {"type": "base64", "media_type": "image/webp", "data": d}
                            for i, d in zip(imgs, ("QUJD", "REVG"))))
        self.assertEqual(c[0], {"type": "text", "text": "[Book page 7]"})
        self.assertEqual(c[-1], {"type": "text", "text": "ask"})

    def test_anthropic_pdf_and_text_unchanged(self):
        self.assertEqual(self.anthropic(("pdf", "UERG"))[0]["type"], "document")
        self.assertEqual(self.anthropic(("text", "hello"))[0], {"type": "text", "text": "hello"})


class ScanChapterDetect(unittest.TestCase):
    TOC = json.dumps({"chapters": [{"title": "Unit 1", "printed_start_page": 1},
                                   {"title": "Unit 2", "printed_start_page": 5},
                                   {"title": "Unit 3", "printed_start_page": 9}]})

    def book(self, n=12):
        b = FakeBook([webp(page_img()) for _ in range(n)])
        b.owner = types.SimpleNamespace(pk=1)
        b.pages.count = lambda: n
        return b

    def test_toc_offset(self):
        kinds = []
        def fake(block, ask, system=None): kinds.append(block[0]); return self.TOC
        with mock.patch.object(services, "_call_ai", fake):
            found, source = services._detect_from_scan(self.book(), 3, types.SimpleNamespace(pk=1))
        self.assertEqual((source, kinds), ("toc", ["images"]))
        self.assertEqual([(c["start"], c["end"]) for c in found], [(3, 6), (7, 10), (11, 12)])

    def test_blurry_toc_gives_nothing_and_no_ai(self):
        datas = [webp(page_img()) for _ in range(6)]
        datas[1] = webp(page_img(blur=8))
        b = FakeBook(datas); b.owner = types.SimpleNamespace(pk=1)
        with mock.patch.object(services, "_call_ai", mock.MagicMock()) as ai:
            self.assertEqual(services._detect_from_scan(b, 1, types.SimpleNamespace(pk=1)), ([], ""))
        ai.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
