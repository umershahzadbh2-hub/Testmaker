#!/usr/bin/env python3
"""Launcher icon aur launch (splash) ka rang: flutter create ke android project mein lagao.

Use: python3 make_icon.py <project_dir>
Pillow chahiye (workflow pip se laga deta hai). Final icon aap ki apni PNG ho to us ko
teacher_app/assets_src/icon.png (1024x1024) mein rakhein: yeh script use hi resize karegi.
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

NAVY = (13, 43, 94, 255)
ORANGE = (255, 138, 31, 255)
WHITE = (255, 255, 255, 255)
SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def draw_icon(px=1024):
    img = Image.new("RGBA", (px, px), NAVY)
    d = ImageDraw.Draw(img)
    u = px / 100.0
    # khuli kitab
    d.rounded_rectangle([20 * u, 30 * u, 49 * u, 72 * u], radius=3 * u, fill=WHITE)
    d.rounded_rectangle([51 * u, 30 * u, 80 * u, 72 * u], radius=3 * u, fill=WHITE)
    for y in (42, 52, 62):
        d.line([25 * u, y * u, 44 * u, y * u], fill=NAVY, width=int(2 * u))
        d.line([56 * u, y * u, 75 * u, y * u], fill=NAVY, width=int(2 * u))
    # orange tick (approve)
    d.line([34 * u, 22 * u, 44 * u, 31 * u, 66 * u, 12 * u], fill=ORANGE, width=int(6 * u), joint="curve")
    return img


def main():
    if len(sys.argv) != 2:
        sys.exit("use: make_icon.py <project_dir>")
    root = Path(sys.argv[1])
    res = root / "android/app/src/main/res"
    if not res.exists():
        sys.exit(f"{res} nahi mila")
    custom = Path(__file__).resolve().parent.parent / "assets_src" / "icon.png"
    base = Image.open(custom).convert("RGBA") if custom.exists() else draw_icon()
    base = base.resize((1024, 1024), Image.LANCZOS)
    for dens, size in SIZES.items():
        out = res / f"mipmap-{dens}" / "ic_launcher.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        base.resize((size, size), Image.LANCZOS).save(out)
    # launch screen: safed ke bajaye gehra neela (app ke splash jaisa, jhatka nahi lagta)
    hit = 0
    for f in list(res.glob("drawable*/launch_background.xml")) + list(res.glob("values*/styles.xml")):
        t = f.read_text(encoding="utf-8")
        t2 = re.sub(r"@android:color/white|#FFFFFFFF|#FFFFFF", "#0D2B5E", t, flags=re.I)
        if t2 != t:
            f.write_text(t2, encoding="utf-8")
            hit += 1
    print(f"OK: icon ({'custom' if custom.exists() else 'default'}) {len(SIZES)} size, launch rang {hit} file")


main()
