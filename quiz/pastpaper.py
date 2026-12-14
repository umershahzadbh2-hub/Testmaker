"""Past paper upload: purane paper ki PDF ya photo se sawal aur paper ka pattern nikalna.

Qadam: file jaanch -> AI se sawal + pattern -> har sawal ki safai -> (dry_run na ho to) sawalon ke bank mein
(manzoor NAHI, review baqi) aur chahein to pattern se SchoolPreset. Asli AI call services._call_ai hai
(provider, key, kharcha-tracking sab wahi).
"""
import base64
import io
import logging
import re

from django.conf import settings
from django.db import transaction

from . import access, scanimg, services
from .lastsettings import TYPES
from .models import Question, SchoolPreset

log = logging.getLogger(__name__)

MAX_QUESTIONS = 150
MAX_PDF_PAGES = 12
MAX_MARKS = 50
PRESET_NAME_MAX = 40

SYSTEM = """You copy questions out of a scanned or printed past exam paper for a teacher's question bank.
Rules:
- Copy each question EXACTLY as printed (same language and script, Urdu stays Urdu). Fix only obvious scan typos.
- Formulas and chemical equations: write them in this plain notation (no backslashes, no LaTeX, no Unicode sub/superscript letters). Maths between dollar signs: $x^2$, $frac{a}{b}$, $sqrt{x}$, $pi r^2$, $a <= b$. Chemistry: ce{H2O}, ce{2H2 + O2 -> 2H2O}, ce{SO4^2-}. Ordinary words and plain numbers need no markup.
- Never invent questions, options or marks. Skip headers, instructions, roll-number boxes, page numbers and ads.
- If a question has parts (a), (b), (c) keep them together inside one "text" with line breaks, as one question.
- "type": MCQ (has options), SHORT (short answer) or LONG (long / essay / detailed answer).
- MCQ: "options" is {"A":..,"B":..,"C":..,"D":..} exactly as printed. "correct" is the letter ONLY if the paper shows
  an answer key or marks it; otherwise guess the most likely correct letter and set "key_given" to false.
- "answer": a short model answer / key points for SHORT and LONG. Write it yourself in the paper's language.
- "marks": the marks printed for that question; 0 if not printed.
- "section": the section name the question sits in (e.g. "Section B"), or "".
- Also describe the paper layout in "pattern". "attempt" is how many questions the student must attempt in a
  section (e.g. "attempt any 6 of 8" gives count 8, attempt 6); use 0 if all must be attempted.
Reply with ONE JSON object and nothing else:
{"pattern":{"title":"","exam_name":"","class_name":"","total_marks":0,"duration_minutes":0,
 "sections":[{"name":"","type":"MCQ|SHORT|LONG","count":0,"attempt":0,"marks_each":0}]},
 "questions":[{"type":"MCQ","text":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct":"A",
 "key_given":true,"answer":"","marks":1,"difficulty":"E|M|H","section":""}]}"""

ASK = "Extract every question and the paper pattern from this past paper. Return the JSON object only."


class PastPaperError(Exception):
    def __init__(self, message, status=400, code="bad_request"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


# ---------------------------------------------------------------- file -> AI block
def max_bytes():
    return int(float(getattr(settings, "PASTPAPER_MAX_MB", 8)) * 1024 * 1024)


def _is_pdf(name, head):
    return head.startswith(b"%PDF") or str(name or "").lower().endswith(".pdf")


def read_block(upload):
    """Upload ki hui file (PDF ya image) -> AI ka content block. Kharab file par PastPaperError."""
    if upload is None:
        raise PastPaperError("Purane paper ki file chunein (PDF ya photo).", 400, "no_file")
    size = getattr(upload, "size", None)
    if size == 0:
        raise PastPaperError("File khali hai.", 400, "bad_file")
    if size is not None and size > max_bytes():
        raise PastPaperError(f"File bohat bari hai. {max_bytes() / 1048576:g} MB se chhoti file chunein.", 413, "too_large")
    data = upload.read(max_bytes() + 1)
    if len(data) > max_bytes():
        raise PastPaperError(f"File bohat bari hai. {max_bytes() / 1048576:g} MB se chhoti file chunein.", 413, "too_large")
    if _is_pdf(getattr(upload, "name", ""), data[:5]):
        try:
            from pypdf import PdfReader
            pages = len(PdfReader(io.BytesIO(data)).pages)
        except Exception:
            raise PastPaperError("Ye PDF khul nahi saki. Dusri file try karein.", 400, "bad_file")
        if pages > MAX_PDF_PAGES:
            raise PastPaperError(f"PDF mein {pages} pages hain. Ek dafa mein {MAX_PDF_PAGES} pages tak chalte hain.",
                                 400, "too_many_pages")
        return ("pdf", base64.b64encode(data).decode())
    try:
        webp, _, _ = scanimg.to_webp(io.BytesIO(data))
    except scanimg.ScanError as e:
        raise PastPaperError(e.message, e.status, e.code)
    return ("images", [(1, base64.b64encode(webp).decode())])


# ---------------------------------------------------------------- AI jawab ki safai
def _int(v, lo=0, hi=10 ** 6):
    try:
        return max(lo, min(hi, int(float(str(v).strip()))))
    except (TypeError, ValueError):
        return 0


def normalize(item):
    """AI ka ek item -> hamara dict, ya None. Past paper mein jawab ki kami theek hai (teacher review karta hai)."""
    if not isinstance(item, dict):
        return None
    qtype = str(item.get("type", "")).strip().upper()
    if qtype not in ("MCQ", "SHORT", "LONG"):
        return None
    text = str(item.get("text", "")).strip()
    if len(text) < services.MIN_TEXT:
        return None
    opts, correct, key_given = {}, "", False
    if qtype == "MCQ":
        raw = item.get("options")
        if isinstance(raw, list):
            raw = dict(zip("ABCD", raw))
        if not isinstance(raw, dict):
            return None
        opts = {str(k).strip().upper(): str(v).strip()[:services.MAX_OPTION] for k, v in raw.items()
                if str(k).strip().upper() in ("A", "B", "C", "D") and str(v).strip()}
        if "A" not in opts or "B" not in opts:
            return None
        correct = str(item.get("correct", "")).strip().upper()[:1]
        if correct not in opts:
            correct = "A"                       # form ko sahi jawab chahiye; teacher review mein theek karega
            key_given = False
        else:
            key_given = item.get("key_given") is not False
    diff = str(item.get("difficulty", "")).strip().upper()[:1]
    return {"qtype": qtype, "text": text, "options": opts, "correct": correct, "key_given": key_given,
            "answer": str(item.get("answer", "") or "").strip(),
            "marks": _int(item.get("marks"), 0, MAX_MARKS),
            "difficulty": diff if diff in ("E", "M", "H") else "M",
            "section": str(item.get("section", "") or "").strip()[:60]}


def _pattern(raw):
    """AI ka pattern -> saaf dict (kabhi crash nahi, kharab ho to khali sections)."""
    raw = raw if isinstance(raw, dict) else {}
    out = {"title": str(raw.get("title", "") or "").strip()[:200],
           "exam_name": str(raw.get("exam_name", "") or "").strip()[:200],
           "class_name": str(raw.get("class_name", "") or "").strip()[:50],
           "total_marks": _int(raw.get("total_marks"), 0, 1000),
           "duration_minutes": _int(raw.get("duration_minutes"), 0, 600), "sections": []}
    for s in raw.get("sections") or []:
        if not isinstance(s, dict):
            continue
        qtype = str(s.get("type", "")).strip().upper()
        count = _int(s.get("count"), 0, 200)
        if qtype not in ("MCQ", "SHORT", "LONG") or not count:
            continue
        attempt = _int(s.get("attempt"), 0, count)
        out["sections"].append({"name": str(s.get("name", "") or "").strip()[:60], "type": qtype, "count": count,
                                "attempt": 0 if attempt >= count else attempt,
                                "marks_each": _int(s.get("marks_each"), 0, MAX_MARKS)})
    return out


def parse(raw):
    """AI ka jawab -> (pattern, [sawal]). Sawal na milen to AIError('empty')."""
    text = (raw or "").strip()
    data = None
    i, j = text.find("{"), text.rfind("}")
    if i != -1 and j > i:
        try:
            import json
            data = json.loads(text[i:j + 1])
        except ValueError:
            data = None
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise services.ai_error("bad_json", retryable=True)
    questions, seen = [], []
    for item in data["questions"][:MAX_QUESTIONS * 2]:
        q = normalize(item)
        if q is None or services.is_duplicate(q["text"], seen):
            continue
        seen.append(services._norm_text(q["text"]))
        questions.append(q)
        if len(questions) >= MAX_QUESTIONS:
            break
    if not questions:
        raise services.ai_error("empty")
    return _pattern(data.get("pattern")), questions


def extract(block):
    """AI se paper parhwao (retry ke saath). Return (pattern, sawal)."""
    last = None
    for attempt in range(max(1, settings.AI_MAX_RETRIES)):
        try:
            return parse(services._call_ai(block, ASK, system=SYSTEM))
        except services.AIError as e:
            last = e
            if not e.retryable:
                raise
    raise last


# ---------------------------------------------------------------- pattern -> preset
def preset_counts(pattern, questions):
    """Pattern se (counts, marks) har type ke liye. Pattern na ho to nikle hue sawalon se.
    'attempt any N of M' ho to N (jitne student hal karta hai) gine jate hain."""
    counts, marks = {"MCQ": 0, "SHORT": 0, "LONG": 0}, {}
    for s in pattern["sections"]:
        counts[s["type"]] += s["attempt"] or s["count"]
        if s["marks_each"] and s["type"] not in marks:
            marks[s["type"]] = s["marks_each"]
    if not any(counts.values()):
        for q in questions:
            counts[q["qtype"]] += 1
    for t in counts:
        if t not in marks:
            seen = [q["marks"] for q in questions if q["qtype"] == t and q["marks"]]
            marks[t] = max(set(seen), key=seen.count) if seen else {"MCQ": 1, "SHORT": 3, "LONG": 5}[t]
    return counts, marks


def preset_preview(pattern, questions):
    counts, marks = preset_counts(pattern, questions)
    return {"counts": counts, "marks": marks, "total_marks": sum(counts[t] * marks[t] for t in counts)}


def save_preset(school, name, pattern, questions):
    """School ka naya SchoolPreset. Naam pehle se ho to ' (2)', ' (3)' lagta hai."""
    counts, marks = preset_counts(pattern, questions)
    base = (re.sub(r"\s+", " ", name or "").strip() or "Past paper")[:PRESET_NAME_MAX - 4]
    taken = set(school.presets.values_list("name", flat=True))
    final, n = base, 2
    while final in taken:
        final = f"{base} ({n})"
        n += 1
    fields = {}
    for qtype, n_f, m_f in TYPES:
        fields[n_f], fields[m_f] = counts[qtype], max(1, marks[qtype])
    return SchoolPreset.objects.create(school=school, name=final, **fields)


# ---------------------------------------------------------------- poora kaam
def _own_texts(user, subject_id):
    qs = access.questions_for(user).filter(subject_id=subject_id).values_list("text", flat=True)[:5000]
    return [services._norm_text(t) for t in qs]


def run(user, upload, subject, dry_run=True, skip_duplicates=True, make_preset=False, preset_name=""):
    """File se sawal nikalo. dry_run: sirf dikhao, kuch save nahi. Jawab JSON ke liye tayyar dict."""
    block = read_block(upload)
    pattern, questions = extract(block)
    seen = _own_texts(user, subject.pk)
    rows = []
    for q in questions:
        dup = services.is_duplicate(q["text"], seen)
        rows.append({**q, "duplicate": dup})
    fresh = [r for r in rows if not (r["duplicate"] and skip_duplicates)]
    report = {"dry_run": bool(dry_run), "pattern": pattern, "preset": preset_preview(pattern, questions),
              "total": len(rows), "duplicates": sum(r["duplicate"] for r in rows),
              "questions": rows, "imported": 0, "preset_id": None, "preset_name": ""}
    if dry_run:
        return report
    objs = []
    for r in fresh:
        o = Question(owner=user, subject=subject, qtype=r["qtype"], text=r["text"], correct=r["correct"],
                     answer_note=r["answer"], difficulty=r["difficulty"],
                     marks=r["marks"] or {"MCQ": 1, "SHORT": 3, "LONG": 5}[r["qtype"]],
                     approved=False)               # purana paper: pehle teacher dekhe, phir manzoor
        for k in "ABCD":
            setattr(o, f"option_{k.lower()}", r["options"].get(k, ""))
        objs.append(o)
    with transaction.atomic():
        if objs:
            Question.objects.bulk_create(objs, batch_size=300)
        if make_preset:
            school = access.school_of(user)
            if school is not None and access.is_school_admin(user):
                p = save_preset(school, preset_name or pattern["exam_name"] or pattern["title"], pattern, questions)
                report["preset_id"], report["preset_name"] = p.pk, p.name
    report["imported"] = len(objs)
    return report
