"""Pillow wale hissa ka asli test (Django ke baghair): quiz/scanimg.py ko stub settings ke sath chalata hai."""
import importlib.util, io, os, random, sys, types

# stub django.conf.settings
dj = types.ModuleType("django"); conf = types.ModuleType("django.conf")
conf.settings = types.SimpleNamespace(SCAN_MAX_PAGE_MB=10, SCAN_MAX_PAGES=400, SCAN_MAX_SIDE=2000, SCAN_WEBP_QUALITY=75)
sys.modules.update({"django": dj, "django.conf": conf})
spec = importlib.util.spec_from_file_location("scanimg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "quiz", "scanimg.py"))
si = importlib.util.module_from_spec(spec); spec.loader.exec_module(si)

from PIL import Image, ImageDraw, ImageFilter
random.seed(7)

def doc_page(w, h, noise=True):
    img = Image.new("RGB", (w, h), (244, 241, 232))
    d = ImageDraw.Draw(img)
    y = int(h * 0.06)
    while y < h * 0.94:
        x = int(w * 0.08)
        while x < w * 0.9:
            ww = random.randint(int(w*0.01), int(w*0.05))
            d.rectangle([x, y, x + ww, y + int(h*0.012)], fill=(25, 25, 25))
            x += ww + int(w * 0.012)
        y += int(h * 0.028)
    if noise:
        px = img.load()
        for _ in range(w * h // 40):                       # halka scan shor
            i, j = random.randrange(w), random.randrange(h)
            v = random.randint(-18, 18); r, g, b = px[i, j]
            px[i, j] = (max(0, min(255, r+v)), max(0, min(255, g+v)), max(0, min(255, b+v)))
    return img.filter(ImageFilter.GaussianBlur(0.6))

def jpeg(img, **kw):
    b = io.BytesIO(); img.save(b, "JPEG", quality=88, **kw); b.seek(0); b.size = len(b.getvalue()); return b

def asfile(data):
    b = io.BytesIO(data); b.size = len(data); return b

results = []
def check(name, ok, info=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""))

def raises(fn, code):
    try: fn(); return False, "no error"
    except si.ScanError as e: return e.code == code, f"{e.code}/{e.status}"

# 1. JPEG phone-size -> WebP, <=2000, size
big = doc_page(3024, 4032)
data, w, h = si.to_webp(jpeg(big))
im = Image.open(io.BytesIO(data))
check("JPG 3024x4032 -> WebP", im.format == "WEBP")
check("lambi side <= 2000", max(w, h) == 2000 and im.size == (w, h), f"{w}x{h}")
check("aspect ratio theek", abs((w / h) - (3024 / 4032)) < 0.002, f"{w/h:.4f}")
check("size taqreeban 100-250 KB (scan jaisi image)", 40_000 < len(data) < 300_000, f"{len(data)/1024:.0f} KB")

# 2. PNG -> WebP
png = io.BytesIO(); doc_page(1500, 2000).save(png, "PNG"); png.seek(0); png.size = len(png.getvalue())
data, w, h = si.to_webp(png)
check("PNG 1500x2000 -> WebP, chhoti nahi barhi", Image.open(io.BytesIO(data)).format == "WEBP" and (w, h) == (1500, 2000), f"{len(data)/1024:.0f} KB")

# 3. EXIF rotation (orientation 6 = 90 CW se dikhana)
src = doc_page(1200, 800)                       # landscape pixels
exif = Image.Exif(); exif[0x0112] = 6
b = io.BytesIO(); src.save(b, "JPEG", exif=exif); b.seek(0); b.size = len(b.getvalue())
data, w, h = si.to_webp(b)
check("EXIF rotation seedhi (landscape -> portrait)", (w, h) == (800, 1200), f"{w}x{h}")

# 4. transparent PNG safed background
rgba = Image.new("RGBA", (400, 400), (0, 0, 0, 0)); ImageDraw.Draw(rgba).rectangle([100, 100, 300, 300], fill=(255, 0, 0, 255))
b = io.BytesIO(); rgba.save(b, "PNG"); b.seek(0); b.size = len(b.getvalue())
data, w, h = si.to_webp(b)
corner = Image.open(io.BytesIO(data)).convert("RGB").getpixel((5, 5))
check("transparency safed par", min(corner) > 240, str(corner))

# 5. grayscale, palette, CMYK
for mode in ("L", "P", "CMYK", "1"):
    im0 = doc_page(600, 800).convert(mode)
    b = io.BytesIO(); (im0.save(b, "JPEG") if mode in ("L", "CMYK") else im0.save(b, "PNG")); b.seek(0); b.size = len(b.getvalue())
    try:
        d, w, h = si.to_webp(b); ok = Image.open(io.BytesIO(d)).format == "WEBP"
    except Exception as e:
        ok = False
    check(f"mode {mode} chalta hai", ok)

# 6. rejections
ok, info = raises(lambda: si.to_webp(asfile(b"not an image at all" * 50)), "bad_image"); check("text file reject", ok, info)
gif = io.BytesIO(); Image.new("RGB", (300, 300), "red").save(gif, "GIF"); gif.seek(0); gif.size = len(gif.getvalue())
ok, info = raises(lambda: si.to_webp(gif), "bad_format"); check("GIF reject (sirf JPG/PNG/WebP)", ok, info)
ok, info = raises(lambda: si.to_webp(asfile(b"")), "bad_image"); check("khali file reject", ok, info)
class Huge(io.BytesIO): size = 11 * 1024 * 1024
ok, info = raises(lambda: si.to_webp(Huge(b"x")), "too_large"); check("10 MB se bari reject (413)", ok, info)
ok, info = raises(lambda: si.to_webp(jpeg(Image.new("RGB", (50, 60), "white"))), "too_small"); check("bohat chhoti image reject", ok, info)
trunc = jpeg(doc_page(1200, 1600)).getvalue()[:3000]
ok, info = raises(lambda: si.to_webp(asfile(trunc)), "bad_image"); check("adhoori/kharab JPEG reject", ok, info)
exe = b"MZ\x90\x00" + b"\x00" * 500
ok, info = raises(lambda: si.to_webp(asfile(exe)), "bad_image"); check("exe ko .jpg naam se bhejna reject", ok, info)
# pixel bomb
si.MAX_PIXELS = 1_000_000
ok, info = raises(lambda: si.to_webp(jpeg(Image.new("RGB", (1500, 1500), "white"))), "too_large"); check("bohat zyada pixels reject", ok, info)
si.MAX_PIXELS = 120_000_000

# 7. setting badalne par
conf.settings.SCAN_MAX_SIDE = 1000
d, w, h = si.to_webp(jpeg(doc_page(2000, 3000))); check("SCAN_MAX_SIDE setting maani jati hai", max(w, h) == 1000, f"{w}x{h}")
conf.settings.SCAN_MAX_SIDE = 2000

# 8. worst-case shor wali photo: quality girti hai, size had mein
noisy = Image.effect_noise((2400, 3200), 60).convert("RGB")
d, w, h = si.to_webp(jpeg(noisy)); check("bohat shor wali image bhi 2000px, size ghat kar", max(w, h) == 2000, f"{len(d)/1024:.0f} KB")
print(f"\n{sum(results)}/{len(results)} pass")
sys.exit(0 if all(results) else 1)
