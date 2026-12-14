"""Book Library Step 7: scan books ke pages AI tak pahunchana.

PDF books ka raasta services._PdfSource hai (pehle jaisa: text, warna un pages ki chhoti PDF). Scan books ke liye
ScanSource: BookPage ki WebP images, har page image/webp ke taur par (Gemini inlineData / Anthropic image block).
Dono ka interface ek hai: page_count, check(ranges), block(s, e), toc_block(n); services._open_source chunnta hai.

Content block (AI ko bhejne ki shakal):
  ("text",   "BOOK PAGES 3-7: ...")
  ("pdf",    base64_pdf)
  ("images", [(page_number, base64_webp), ...])

Dhundla page: AI andaze se sawal na banaye, is liye scan pages bhejne se pehle jaanchte hain. Khali page (kitab mein
aam hota hai) ghalti nahi; sirf woh page jis mein likhai to hai magar lakeeren saaf nahi (blur) ya bohat andhera.
Is module ko Django models ki zaroorat nahi; sirf settings (getattr, default ke saath), Pillow aur pypdf.
"""
import base64
import io
import logging

from django.conf import settings

log = logging.getLogger(__name__)

TILE = 250                  # jaanch ke tile ka size (pixels, BLUR_SIDE par)
TOP_TILES = 3               # sab se saaf itne tiles ka average
BLUR_SIDE = 1000            # jaanch ke liye har page is chaudai par laya jata hai (size se azaad score)
BLANK_STD = 6.0             # pixel ka farq is se kam ho to page khali hai (ghalti nahi)
MAX_REPORT = 12             # error mein ziyada se ziyada itne page number likhte hain


class SourceError(Exception):
    """Pages parhe nahi ja sake. kind: 'blurry' (dhundle), 'missing' (image file nahi mili), 'pdf_open'."""
    def __init__(self, message, kind="", pages=()):
        super().__init__(message)
        self.kind, self.pages = kind, list(pages)


# ---------------------------------------------------------------- settings
def blur_min():
    """Is se kam 'sharpness' wala (likhai wala) page dhundla maana jata hai. 0 likhein to jaanch band.
    Naap (nakli pages par): saaf page 590 se upar (2 line wala Urdu page bhi), halka dhundla (blur 1) 590+, dhundla
    (blur 2 ya zyada) 120-165 par ruk jata hai. 300 dono ke beech hai. Asli phone photos par dekh kar badal sakte hain."""
    return float(getattr(settings, "SCAN_BLUR_MIN", 300.0))


def max_request_bytes():
    """Ek AI request mein pages ki images ka kul size (bytes). Is se bara ho to images chhoti ki jati hain."""
    return int(float(getattr(settings, "SCAN_AI_MAX_MB", 6)) * 1024 * 1024)


# ---------------------------------------------------------------- image quality
def sharpness(image_bytes):
    """(sharpness, contrast). Page ko 1000 px chaudai par laakar tiles (250 px) mein baantte hain; har tile ki lakeeron ka
    farq (Laplacian ka variance) naapte hain aur sab se saaf 3 tiles ka average lete hain. Is se kam likhai wala page
    (sirf ek heading ya tasveer) ghalat dhundla nahi thehrta, jab ke dhundla page ke sab tiles kamzor rehte hain.
    contrast = poore page ke pixel ka standard deviation (khali page ~0)."""
    from PIL import Image, ImageFilter, ImageStat
    img = Image.open(io.BytesIO(image_bytes))
    img.load()
    img = img.convert("L")
    w, h = img.size
    if w != BLUR_SIDE:
        img = img.resize((BLUR_SIDE, max(1, round(h * BLUR_SIDE / w))), Image.LANCZOS)
    contrast = ImageStat.Stat(img).stddev[0]
    lap = img.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    W, H = lap.size
    scores = []
    for top in range(0, max(H - TILE // 2, 1), TILE):
        for left in range(0, max(W - TILE // 2, 1), TILE):
            scores.append(ImageStat.Stat(lap.crop((left, top, min(left + TILE, W), min(top + TILE, H)))).var[0])
    scores.sort(reverse=True)
    top = scores[:TOP_TILES] or [0.0]
    return sum(top) / len(top), contrast


def is_blurry(image_bytes):
    """True agar page mein likhai hai magar saaf nahi. Khali page False."""
    floor = blur_min()
    if floor <= 0:
        return False
    sharp, contrast = sharpness(image_bytes)
    if contrast < BLANK_STD:
        return False
    return sharp < floor


def _page_list(numbers):
    nums = sorted(set(numbers))
    shown = ", ".join(str(n) for n in nums[:MAX_REPORT])
    return shown + (f" aur {len(nums) - MAX_REPORT} aur" if len(nums) > MAX_REPORT else "")


def blurry_message(numbers):
    return (f"Page {_page_list(numbers)} dhundle ya saaf nahi hain, is liye AI inhein theek se nahi parh sakta "
            "aur andaze se sawal nahi banayega. In pages ki dobara saaf photo lein (Page badlein), "
            "phir sawal banayein.")


def _shrink(data, side):
    """Image ko lambi side `side` tak chhota karke dobara WebP (request ka size had mein rakhne ke liye)."""
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    w, h = img.size
    if max(w, h) > side:
        scale = side / max(w, h)
        img = img.convert("RGB").resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "WEBP", quality=70, method=4)
    return buf.getvalue()


# ---------------------------------------------------------------- sources
class ScanSource:
    kind = "scan"

    def __init__(self, book):
        self.book = book
        self._pages = {p.number: p for p in book.pages.all()}
        self.page_count = max(self._pages) if self._pages else 0
        self._bytes = {}
        self._score = {}

    def _data(self, number):
        if number in self._bytes:
            return self._bytes[number]
        page = self._pages.get(number)
        if page is None:
            raise SourceError(f"Page {number} nahi mila.", kind="missing", pages=[number])
        try:
            with page.image.open("rb") as fh:
                data = fh.read()
        except (FileNotFoundError, ValueError, OSError):
            raise SourceError(f"Page {number} ki image server par nahi mili. Is page ki dobara photo lein.",
                              kind="missing", pages=[number])
        self._bytes[number] = data
        return data

    def blurry_pages(self, numbers):
        bad = []
        for n in sorted(set(numbers)):
            if n not in self._score:
                try:
                    self._score[n] = is_blurry(self._data(n))
                except SourceError:
                    raise
                except Exception:
                    log.warning("page %s ki jaanch nahi ho saki", n)
                    self._score[n] = False           # jaanch na ho paye to rukawat nahi
            if self._score[n]:
                bad.append(n)
        return bad

    def check(self, ranges):
        """Kaam shuru hone se pehle chune hue sab pages ki jaanch: dhundle page ho to SourceError (AI ka kharcha nahi)."""
        numbers = set()
        for r in ranges:
            numbers.update(range(int(r["start"]), int(r["end"]) + 1))
        bad = self.blurry_pages(numbers)
        if bad:
            raise SourceError(blurry_message(bad), kind="blurry", pages=bad)

    def block(self, s, e):
        numbers = list(range(s, e + 1))
        bad = self.blurry_pages(numbers)
        if bad:
            raise SourceError(blurry_message(bad), kind="blurry", pages=bad)
        blobs = [(n, self._data(n)) for n in numbers]
        side = int(getattr(settings, "SCAN_MAX_SIDE", 2000))
        while sum(len(d) for _, d in blobs) > max_request_bytes() and side > 800:
            side = int(side * 0.8)                   # request bari ho to images thori chhoti
            blobs = [(n, _shrink(d, side)) for n, d in blobs]
        return ("images", [(n, base64.b64encode(d).decode()) for n, d in blobs])

    def toc_block(self, n):
        return self.block(1, min(5, n))              # scan mein fehrist ke liye shuru ke 5 pages kaafi


def source_text(block):
    """Grounding (evidence jaanchne) ke liye sirf text block ka matn; PDF/images ke liye None."""
    return block[1] if block and block[0] == "text" else None
