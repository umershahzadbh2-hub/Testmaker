"""Paper ko asli PDF file me banana (ReportLab). Browser print par bharosa nahi."""
import io, re
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

from . import mathtext

ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_urdu_ready = None


def _urdu_font():
    """Urdu/Arabic font register karo (agar mile) aur shaping libraries check karo. Naam ya None."""
    global _urdu_ready
    if _urdu_ready is not None:
        return _urdu_ready or None
    _urdu_ready = False
    try:
        import arabic_reshaper, bidi.algorithm  # noqa: F401
    except ImportError:
        return None
    candidates = [getattr(settings, "PDF_URDU_FONT", "")]
    fonts_dir = Path(settings.BASE_DIR) / "fonts"
    if fonts_dir.is_dir():
        candidates += sorted(str(p) for p in fonts_dir.glob("*.ttf"))
    for path in candidates:
        if path and Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont("Urdu", path))
                _urdu_ready = "Urdu"
                return "Urdu"
            except Exception:
                continue
    return None


_math_ready = None


def _math_font():
    """Math/science symbols (Greek, root, arrow, <=) ke liye Unicode font register karo. Naam ya None.
    Pehle PDF_MATH_FONT, phir assets/math/DejaVuSans.ttf (project ke sath), phir system ke aam fonts."""
    global _math_ready
    if _math_ready is not None:
        return _math_ready or None
    _math_ready = False
    candidates = [getattr(settings, "PDF_MATH_FONT", ""),
                  str(Path(settings.BASE_DIR) / "assets" / "math" / "DejaVuSans.ttf"),
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                  "/usr/share/fonts/dejavu/DejaVuSans.ttf",
                  "C:/Windows/Fonts/seguisym.ttf", "C:/Windows/Fonts/arial.ttf"]
    for path in candidates:
        if path and Path(path).is_file():
            try:
                pdfmetrics.registerFont(TTFont("MathSym", path))
                _math_ready = "MathSym"
                return "MathSym"
            except Exception:
                continue
    return None


def _shape(text):
    import arabic_reshaper
    from bidi.algorithm import get_display
    return get_display(arabic_reshaper.reshape(text))


def P(text, style, rtl_style=None):
    """Text ko safe Paragraph banata hai. Urdu ho aur font mil jaye to shaping + right-align."""
    text = str(text or "")
    font = _urdu_font() if ARABIC.search(text) else None
    if font:
        text = "<br/>".join(escape(_shape(line)) for line in text.split("\n"))
        st = ParagraphStyle("u", parent=style, fontName=font, alignment=TA_RIGHT, leading=style.leading + 3)
        return Paragraph(text, st)
    return Paragraph(escape(text).replace("\n", "<br/>"), style)


def PM(text, style):
    """Sawal/option/jawab ka Paragraph: P() jaisa, magar math aur chemistry ($x^2$, ce{H2O}) sahi shakal mein.
    Urdu text mein sub/super ke Unicode harf Urdu font mein nahi hote, is liye wahan seedha (plain) roop istemal hota hai."""
    text = str(text or "")
    if ARABIC.search(text):
        font = _urdu_font()
        if font:
            cmap = pdfmetrics.getFont(font).face.charToGlyph
            return P(mathtext.to_plain(text, lambda ch: ord(ch) in cmap), style)
        return P(mathtext.to_plain(text, lambda ch: not mathtext._needs_font(ch)), style)
    try:
        return Paragraph(mathtext.to_rl(text, _math_font()), style)
    except Exception:           # markup ki koi ghalti PDF na roke: seedha text chhap do
        return P(mathtext.to_plain(text, lambda ch: not mathtext._needs_font(ch)), style)


class _NumberedCanvas(rl_canvas.Canvas):
    footer_text = ""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont("Helvetica", 8)
            self.setFillColor(colors.grey)
            self.drawString(15 * mm, 9 * mm, self.footer_text[:90])
            self.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def build_paper_pdf(paper, prof, teacher_name, sections, tot, key=False):
    """PDF bytes. sections/tot: quiz.layout.build_sections() aur totals() ka nateeja (HTML print se wohi structure)."""
    buf = io.BytesIO()
    W = A4[0] - 30 * mm
    base = ParagraphStyle("b", fontName="Helvetica", fontSize=10.5, leading=14)
    small = ParagraphStyle("s", parent=base, fontSize=9, leading=11)
    center = ParagraphStyle("c", parent=base, alignment=TA_CENTER)
    iname = ParagraphStyle("in", parent=center, fontName="Helvetica-Bold", fontSize=18, leading=21)
    exam = ParagraphStyle("ex", parent=center, fontSize=10, leading=12)
    title = ParagraphStyle("t", parent=center, fontName="Helvetica-Bold", fontSize=15, leading=18)
    h3 = ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=11.5, spaceBefore=10, spaceAfter=2,
                        keepWithNext=1)
    qline = ParagraphStyle("ql", parent=base, fontName="Helvetica-Bold", spaceAfter=6, keepWithNext=1)
    keyrow = ParagraphStyle("kr", parent=base, textColor=colors.HexColor("#0a7a2a"), fontName="Helvetica-Bold",
                            borderColor=colors.HexColor("#0a7a2a"), borderWidth=0.6, borderPadding=4, spaceAfter=10,
                            spaceBefore=4)
    ans = ParagraphStyle("an", parent=base, textColor=colors.HexColor("#0a7a2a"), fontName="Helvetica-Bold", leftIndent=14)
    opt = ParagraphStyle("op", parent=base, fontSize=10, leading=13)

    story = []
    tpl = paper.tpl

    # ---- institute header ----
    head_cells = []
    logo_ok = False
    if getattr(prof, "logo", None):
        try:
            iw, ih = ImageReader(prof.logo.path).getSize()
            h = 20 * mm
            head_cells.append(Image(prof.logo.path, width=h * iw / ih, height=h, kind="proportional"))
            logo_ok = True
        except Exception:
            pass
    txt = []
    if prof.institute_name:
        txt.append(P(prof.institute_name, iname))
    sub = " · ".join(x for x in (prof.address, prof.phone) if x)
    if sub:
        txt.append(P(sub, ParagraphStyle("sub", parent=center, fontSize=9, leading=11)))
    if txt:
        if logo_ok:
            t = Table([[head_cells[0], txt]], colWidths=[34 * mm, W - 34 * mm])
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (0, 0), "CENTER")]))
            story.append(t)
        else:
            story.extend(txt)
    elif logo_ok:
        story.append(head_cells[0])
    if txt or logo_ok:
        story.append(Spacer(1, 3))
        line = Table([[""]], colWidths=[W], rowHeights=[3])
        line.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 1.2, colors.black),
                                  ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black)]))
        story += [line, Spacer(1, 6)]

    # ---- title ----
    if tpl["heading"]:
        story.append(P(tpl["heading"], exam))
    if paper.exam_name:
        story.append(P(paper.exam_name.upper(), exam))
    story.append(P(paper.title, title))
    if key:
        story.append(Spacer(1, 3))
        story.append(P("ANSWER KEY", ParagraphStyle("k", parent=center, fontName="Helvetica-Bold", fontSize=10)))
    story.append(Spacer(1, 6))

    # ---- info table ----
    blank = "__________"
    date = paper.exam_date.strftime("%d %b %Y") if paper.exam_date else blank
    info = [
        [P(f"Subject: {paper.subject}", base),
         P(f"Class: {paper.class_name or blank}", base), P(f"Date: {date}", base)],
        [P(f"Time: {paper.duration_minutes} min", base), P(f"Total marks: {tot['marks_str']}", base),
         P(f"Teacher: {teacher_name or blank}", base)],
    ]
    it = Table(info, colWidths=[W / 3] * 3)
    it.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [it, Spacer(1, 8)]

    if not key and tpl["show_student_box"]:
        st = Table([[P("Name:", base), "", P("Roll No:", base), ""]],
                   colWidths=[18 * mm, W * 0.5 - 18 * mm - 4 * mm, 22 * mm, W * 0.5 - 22 * mm])
        st.setStyle(TableStyle([("LINEBELOW", (1, 0), (1, 0), 0.6, colors.black),
                                ("LINEBELOW", (3, 0), (3, 0), 0.6, colors.black), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
        story += [st, Spacer(1, 8)]
    if not key and tpl["show_marks_table"]:
        rows = [["Section", "Questions", "Max marks", "Marks obtained"]]
        for sec in sections:
            rows.append([f"{sec['letter']} - {sec['title']}", sec["count"], sec["marks_str"], ""])
        rows.append(["Total", tot["count"], tot["marks_str"], ""])
        mt = Table(rows, colWidths=[W * 0.34, W * 0.2, W * 0.2, W * 0.26])
        mt.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.6, colors.black), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9.5), ("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story += [mt, Spacer(1, 8)]

    instr = paper.instructions or tpl["instructions"]
    if instr:
        box = Table([[P("Instructions: " + instr, small)]], colWidths=[W])
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.black)]))
        story += [box, Spacer(1, 4)]

    # ---- sections A / B / C ----
    for sec in sections:
        head = [P(f"Section {sec['letter']} - {sec['title']}", h3),
                P(f"{sec['instruction']}  {sec['rule']}", qline)]
        if key and sec["key_row"]:
            head.append(P(sec["key_row"], keyrow))
        for it in sec["items"]:
            tag = f"  [{it['marks']}]" if sec["mixed"] else ""
            block = [PM(f"{it['n']}. {it['text']}{tag}", base)]
            if sec["code"] == "MCQ":
                opts = [PM(f"({k}) {v}", opt) for k, v in it["options"]]
                if opts:
                    if len(opts) % 2:
                        opts.append("")
                    grid = Table([opts[i:i + 2] for i in range(0, len(opts), 2)], colWidths=[(W - 8 * mm) / 2] * 2)
                    grid.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 14), ("TOPPADDING", (0, 0), (-1, -1), 1),
                                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                    block.append(grid)
                if key:
                    block.append(P(f"Answer: {it['correct']}", ans))
            elif key:
                block.append(PM(it["answer"] or "-", ans))
            else:
                ln = Table([[""]] * it["lines"], colWidths=[W], rowHeights=[8 * mm] * it["lines"])
                ln.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999"))]))
                block.append(ln)
            block.append(Spacer(1, 6))
            story.append(KeepTogether(head + block))     # heading hamesha pehle sawal ke saath, akela nahi
            head = []

    story.append(Spacer(1, 8))
    story.append(P("- END OF PAPER -", ParagraphStyle("e", parent=center, fontSize=9, textColor=colors.grey)))
    if not key and tpl["show_signatures"]:
        story.append(Spacer(1, 22))
        sg = Table([["Invigilator", "Checked by", "Parent / Guardian"]], colWidths=[W / 3] * 3)
        sg.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.6, colors.black), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                ("FONTSIZE", (0, 0), (-1, -1), 9), ("LEFTPADDING", (0, 0), (-1, -1), 20),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 20)]))
        story.append(KeepTogether([sg]))

    footer = " | ".join(x for x in (prof.institute_name, paper.title) if x)

    class Canvas(_NumberedCanvas):
        # footer Helvetica me hai, is liye Urdu naam ho to chhod do
        footer_text = "" if ARABIC.search(footer) else footer

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=paper.title, author=teacher_name or "Test Maker")
    doc.build(story, canvasmaker=Canvas)
    return buf.getvalue()
