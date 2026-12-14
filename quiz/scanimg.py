"""Scan page ki image ki jaanch aur WebP (Book Library Step 5). Django ke models se bandha nahi (sirf settings).

Rules: size <= SCAN_MAX_PAGE_MB, asli JPEG/PNG/WebP, EXIF rotation seedhi, lambi side <= SCAN_MAX_SIDE,
WebP quality SCAN_WEBP_QUALITY (75). Kharab ya jaali file par ScanError.
"""
import io
import logging

from django.conf import settings

log = logging.getLogger(__name__)

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_SIDE = 100                     # is se chhoti image asli page nahi ho sakti
MAX_PIXELS = 120_000_000           # decompression-bomb se bachao (12000 x 10000)
SOFT_MAX_BYTES = 350 * 1024        # is se bari WebP aaye to quality thori kam karke dobara koshish
LOWER_QUALITIES = (65, 55)


class ScanError(Exception):
    def __init__(self, message, status=400, code="bad_request", **extra):
        super().__init__(message)
        self.message, self.status, self.code, self.extra = message, status, code, extra


# ---------------------------------------------------------------- settings
def max_page_bytes():
    return int(float(getattr(settings, "SCAN_MAX_PAGE_MB", 10)) * 1024 * 1024)


def max_pages():
    return int(getattr(settings, "SCAN_MAX_PAGES", 400))


def max_side():
    return int(getattr(settings, "SCAN_MAX_SIDE", 2000))


def webp_quality():
    return int(getattr(settings, "SCAN_WEBP_QUALITY", 75))


# ---------------------------------------------------------------- image -> WebP
def to_webp(fileobj):
    """Upload ki hui image ko jaanch kar WebP bana do. Return (bytes, width, height).

    Rules: size <= SCAN_MAX_PAGE_MB, asli JPEG/PNG/WebP, EXIF rotation seedhi, lambi side <= SCAN_MAX_SIDE,
    transparency safed par. Kharab ya jaali file par ScanError."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    size = getattr(fileobj, "size", None)
    if size is not None and size > max_page_bytes():
        raise ScanError(f"Image bohat bari hai. Ek page {max_page_bytes() / 1048576:g} MB se chhota hona chahiye.",
                        413, "too_large")
    if size == 0:
        raise ScanError("Image khali hai.", 400, "bad_image")
    try:
        fileobj.seek(0)
    except Exception:
        pass
    try:
        img = Image.open(fileobj)
        fmt = img.format
        if fmt not in ALLOWED_FORMATS:
            raise ScanError("Sirf JPG, PNG ya WebP image bhejein.", 400, "bad_format")
        w, h = img.size
        if w * h > MAX_PIXELS:
            raise ScanError("Image ka size (pixels) bohat zyada hai. Chhoti image bhejein.", 413, "too_large")
        if min(w, h) < MIN_SIDE:
            raise ScanError("Image bohat chhoti hai. Page ki saaf tasveer bhejein.", 400, "too_small")
        limit = max_side()
        if fmt == "JPEG":
            img.draft("RGB", (limit, limit))        # bari JPEG tez aur kam memory se khulti hai
        img.load()
        img = ImageOps.exif_transpose(img)           # phone ki rotation seedhi
        img = _flatten(img)
        w, h = img.size
        if max(w, h) > limit:
            scale = limit / max(w, h)
            img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
        data = _encode(img)
        return data, img.size[0], img.size[1]
    except ScanError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError,
            Image.DecompressionBombWarning):
        raise ScanError("Yeh asli image nahi lagti ya kharab hai. Dobara photo lein.", 400, "bad_image")
    except Exception:
        log.exception("scan image processing failed")
        raise ScanError("Image process nahi ho saki. Dobara koshish karein.", 400, "bad_image")


def _flatten(img):
    """RGB banao; transparency ho to safed background par."""
    from PIL import Image
    mode = img.mode
    if mode == "RGB":
        return img
    if mode in ("RGBA", "LA", "PA") or (mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    if mode.startswith("I") or mode == "F":          # 16-bit grayscale
        try:
            img = img.point(lambda v: v * (1 / 256)).convert("L")
        except Exception:
            pass
    return img.convert("RGB")


def _encode(img):
    data = b""
    for quality in (webp_quality(), *LOWER_QUALITIES):
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=quality, method=4)
        data = buf.getvalue()
        if len(data) <= SOFT_MAX_BYTES or quality <= LOWER_QUALITIES[-1]:
            break
    return data


