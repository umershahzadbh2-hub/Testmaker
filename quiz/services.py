"""Book (PDF ya scan) se AI ke zariye questions banana: exact tadad, chapter-wise taqseem, background job."""
import base64, difflib, hashlib, io, json, logging, re, socket, threading, time, urllib.request, urllib.error
from datetime import timedelta

from django.conf import settings
from django.db import connections, transaction
from django.utils import timezone
from pypdf import PdfReader, PdfWriter

from . import errors, aiusage, pagesource

log = logging.getLogger(__name__)

SYSTEM = """You are an expert exam-paper setter for school teachers. You write questions ONLY from the book content you are given.
A teacher will print these questions in an exam without editing them, so every question must be correct, clear and fair.

Grounding:
- Never use outside knowledge; every question and answer must be supported by the given pages.
- For every question, copy a short VERBATIM quote (5-25 words, exactly as written in the pages) that proves the answer into "evidence".
- If you cannot find a quote that proves the answer, do not write that question.
- Skip trivia: page numbers, publisher info, table-of-contents entries, author biographies, exercise instructions.

Quality (check each question silently before you write it):
- The question must make complete sense on its own on an exam paper. Never refer to "the text", "the passage above", "page 12", "the figure/diagram/picture" or any item the student cannot see.
- Test understanding, not only memory: mix recall, understanding and application, as the difficulty asks.
- Use clear, simple wording suited to school students. One idea per question. No trick questions, no double negatives.
- Every question must be different from the others; do not repeat or rephrase the same idea.
- MCQs: exactly 4 options (A-D), exactly one clearly correct and the other three clearly wrong but plausible.
  Options must be similar in length and style, must not repeat each other, and must not hint at the answer.
  Never use "All of the above", "None of the above" or "Both A and B". Spread the correct letter across A-D.
- SHORT questions: a clear question plus a concise model answer (1-3 sentences) taken from the text.
- LONG questions: an essay / explanation / describe-in-detail question. The "answer" is a model answer written as
  short key points (a numbered list inside one string) that a teacher can mark against.
- Formulas and symbols (maths, science): write them in this plain notation, in questions, options and answers. No backslashes, no LaTeX, no Unicode sub/superscript letters. Maths goes between dollar signs: $x^2 + 3x - 4 = 0$, $frac{a}{b}$, $sqrt{x}$, $pi r^2$, $a <= b$, $3 times 4$. Chemistry: ce{H2O}, ce{2H2 + O2 -> 2H2O}, ce{Fe^3+}, ce{SO4^2-}. Ordinary words and plain numbers need no markup.
- Create exactly the number of questions of each type that the user asks for. Never add extra questions.
- Do not write marks; the teacher decides marks.
- Spelling, grammar and script must be correct. Write Urdu in proper Urdu script and English in proper English.
- Reply with ONE JSON object and nothing else, in this shape:
{"questions":[
 {"type":"MCQ","text":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"correct":"A","evidence":"...","difficulty":"E|M|H"},
 {"type":"SHORT","text":"...","answer":"...","evidence":"...","difficulty":"E|M|H"},
 {"type":"LONG","text":"...","answer":"1) ... 2) ... 3) ...","evidence":"...","difficulty":"E|M|H"}]}"""

LANG = {"same": "Write the questions in the same language and script as the book.",
        "urdu": "Write the questions in Urdu (Urdu script).",
        "english": "Write the questions in English."}

TYPES = ("MCQ", "SHORT", "LONG")


class AIError(RuntimeError):
    """AI call ki ghalti. retryable=True ho to dobara koshish ho sakti hai (429, 5xx, internet, kharab JSON)."""
    def __init__(self, message, retryable=False, kind=""):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable


class JobStopped(Exception):
    """Job cancel hua ya time khatam: thread ko ruk jana chahiye."""


def _chunks(start, end, size):
    p = start
    while p <= end:
        yield p, min(p + size - 1, end)
        p += size


def _content_block(reader, s, e):
    """Text mile to ("text", ...) warna (scanned/Urdu font issue) un pages ki chhoti PDF ("pdf", base64)."""
    text = "\n".join((reader.pages[i - 1].extract_text() or "") for i in range(s, e + 1)).strip()
    if len(text) >= 200 * (e - s + 1) * 0.5:
        return ("text", f"BOOK PAGES {s}-{e}:\n\n{text[:40000]}")
    w = PdfWriter()
    for i in range(s, e + 1):
        w.add_page(reader.pages[i - 1])
    buf = io.BytesIO(); w.write(buf)
    return ("pdf", base64.b64encode(buf.getvalue()).decode())


class _PdfSource:
    """PDF book ke pages (pehle jaisa). PdfReader aur _content_block yahin ke naam se bulaye jate hain."""
    kind = "pdf"

    def __init__(self, book):
        try:
            self.reader = PdfReader(book.file.path)
            self.page_count = len(self.reader.pages)
        except Exception:
            raise AIError(errors.PDF_OPEN)

    def check(self, ranges):
        return None

    def block(self, s, e):
        return _content_block(self.reader, s, e)

    def toc_block(self, n):
        return _content_block(self.reader, 1, min(10, n))


def _open_source(book):
    """Book ka page source: PDF ya scan (WebP pages). Khul na sake to AIError (saaf paigham ke saath)."""
    if book.source == book.SCAN:
        if not book.pages.exists():
            raise AIError(errors.SCAN_NO_PAGES)
        return pagesource.ScanSource(book)
    return _PdfSource(book)


def _source_call(fn, *args):
    """Source ke kaam (check/block) chalao; dhundle ya ghayab page ki ghalti ko AIError bana do (retry nahi)."""
    try:
        return fn(*args)
    except pagesource.SourceError as e:
        kind = "blurry" if e.kind == "blurry" else "scan_missing"
        raise AIError(str(e), retryable=False, kind=kind)


# ---------------- AI providers ----------------
def _call_anthropic(block, ask, system=None):
    import anthropic
    if not settings.ANTHROPIC_API_KEY:
        raise ai_error("no_key")
    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=180)
    kind, data = block
    if kind == "images":          # scan pages: har page ke aage uska number, phir image (image/webp)
        parts = []
        for number, b64 in data:
            parts.append({"type": "text", "text": f"[Book page {number}]"})
            parts.append({"type": "image", "source": {"type": "base64", "media_type": "image/webp", "data": b64}})
    else:
        parts = [{"type": "text", "text": data} if kind == "text" else
                 {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}]
    msg = client.messages.create(
        model=settings.ANTHROPIC_MODEL, max_tokens=8000, temperature=0.3, system=system or SYSTEM,
        messages=[{"role": "user", "content": [*parts, {"type": "text", "text": ask}]}])
    u = getattr(msg, "usage", None)
    aiusage.record("anthropic", settings.ANTHROPIC_MODEL, getattr(u, "input_tokens", 0), getattr(u, "output_tokens", 0))
    return "".join(b.text for b in msg.content if b.type == "text")


# kind: (kya hua aur kyun, admin ab kya kare, teacher ab kya kare)
_ASK_ADMIN = "School admin se kahein ke AI key check karein."
_LATER = "Thori dair baad 'Dobara koshish' karein."
AI_HELP = {
    "no_key": ("AI key set nahi hai, is liye sawal nahi ban sakte.",
               "Django admin > Schools mein Gemini key lagayein.", "School admin se kahein ke AI key lagayein."),
    "bad_key": ("AI key qabool nahi hui (key ghalat ya band hai).",
                "Django admin > Schools mein sahi Gemini key lagayein, ya server ki .env wali key check karein.", _ASK_ADMIN),
    "quota": ("AI key ka quota ya balance khatam ho gaya hai.",
              "AI provider par billing check karein, ya Django admin > Schools mein doosri key lagayein.",
              "School admin ko batayein. Free quota ho to kal dobara koshish karein."),
    "rate": ("AI ki limit lag gayi: kam waqt mein bohat zyada requests.",
             "2-3 minute baad 'Dobara koshish' karein.", "2-3 minute baad 'Dobara koshish' karein."),
    "model": ("AI model nahi mila.", "Server ki .env mein AI model ka naam check karein.", "School admin ko batayein."),
    "network": ("AI server se rabta nahi ho saka.", "Server ka internet check karein. " + _LATER, _LATER),
    "server": ("AI service abhi masle mein hai.", _LATER, _LATER),
    "request": ("AI ne yeh request qabool nahi ki.", "Chhota hissa chunein. Masla rahe to server log dekhein.",
                "Chhota hissa chunein. Masla rahe to school admin ko batayein."),
    "bad_json": ("AI ka jawab theek shakal mein nahi aaya.", "'Dobara koshish' karein, ya chhota hissa chunein.",
                 "'Dobara koshish' karein, ya chhota hissa chunein."),
    "blurry": ("Kuch pages dhundle hain.", "Teacher se kahein ke un pages ki saaf photo lein.",
               "Un pages ki dobara saaf photo lein (Page badlein)."),
    "scan_missing": ("Scan page ki image server par nahi mili.", "Media folder aur backup check karein.",
                     "Us page ki dobara photo lein ya school admin ko batayein."),
    "empty": ("AI ne in pages se koi jawab nahi diya.", "Doosre pages ya chapter chun kar dekhein.",
              "Doosre pages ya chapter chun kar dekhein."),
}


def ai_error(kind, retryable=False, lead=""):
    return AIError(lead or AI_HELP[kind][0], retryable=retryable, kind=kind)


def explain(err, user):
    """Teacher/admin ke liye paigham: kya hua + ab kya karein (user ke role ke hisaab se)."""
    msg = _scrub(err)
    kind = getattr(err, "kind", "")
    if kind not in AI_HELP:
        return msg
    from .access import is_school_admin
    try:
        with transaction.atomic():
            admin = is_school_admin(user)
    except Exception:
        admin = False
    return f"{msg} {AI_HELP[kind][1 if admin else 2]}"


def key_problem(school, user):
    """Job banane se pehle: koi AI key hai? Nahi to paigham, warna None."""
    if not getattr(settings, "AI_KEY_PRECHECK", True) or school.gemini_api_key:
        return None
    key = settings.GEMINI_API_KEY if settings.AI_PROVIDER == "gemini" else settings.ANTHROPIC_API_KEY
    return None if key else explain(ai_error("no_key"), user)


def _http_kind(status, detail):
    """Provider ke HTTP status aur jawab se ghalti ki qisam."""
    d = (detail or "").lower()
    if status == 402 or "credit balance" in d or (status == 429 and "perday" in d):
        return "quota"
    if status == 429:
        return "rate"
    if status in (401, 403) or (status == 400 and "api key" in d):
        return "bad_key"
    if status == 404:
        return "model"
    return "server" if status >= 500 else "request"


def _gemini_keys():
    """(keys, school_ki_apni_hain). Maujooda AI context ke school ki keys pehle; na hon to global GEMINI_API_KEY."""
    sid = aiusage.current().get("school_id")
    if sid:
        try:
            from .models import School
            keys = School.objects.get(pk=sid).gemini_api_keys
            if keys:
                return keys, True
        except Exception as e:          # school ki key parhne mein masla ho to global key par chalo
            log.warning("School Gemini key parhne mein masla: %s", type(e).__name__)
    return [settings.GEMINI_API_KEY], False


# Jin ghaltiyon par agli key try karni hai, aur nakam key ko kitne second peeche rakhna hai
_KEY_COOLDOWN = {"rate": 60, "quota": 3600, "bad_key": 600}
_resting = {}       # key ka hash -> kis waqt tak aakhir mein rakhein (sirf is process ki yaad)


def _key_id(key):
    return hashlib.sha256(key.encode()).hexdigest()


def _call_gemini_keys(block, ask, system, keys, own_key):
    """School ki keys bari bari try karo. Quota/limit/kharab key par agli; baqi ghalti par foran ruk jao."""
    now = time.monotonic()
    # haal mein nakam hui keys aakhir mein (chhorte nahi: sab nakam hon to bhi try hoti hain)
    ordered = sorted(keys, key=lambda k: max(_resting.get(_key_id(k), 0), now))
    errors_seen = []
    for n, key in enumerate(ordered, 1):
        try:
            text = _call_gemini(block, ask, system, key=key, own_key=own_key)
        except AIError as e:
            kind = getattr(e, "kind", "")
            if kind not in _KEY_COOLDOWN:
                raise
            _resting[_key_id(key)] = time.monotonic() + _KEY_COOLDOWN[kind]
            errors_seen.append(e)
            if n < len(ordered):
                log.warning("Gemini key %s/%s nakam (%s), agli key try ho rahi hai", n, len(ordered), kind)
        else:
            _resting.pop(_key_id(key), None)
            return text
    # koi key abhi retry ke qabil ho to wahi ghalti do, taake job dobara koshish kare
    raise next((e for e in errors_seen if e.retryable), errors_seen[-1])


def _call_gemini(block, ask, system=None, key=None, own_key=False):
    if key is None:
        keys, own_key = _gemini_keys()
        key = keys[0]
    if not key:
        raise AIError("Gemini key set nahi hai. School ki key admin mein likhein ya .env mein GEMINI_API_KEY likhein.")
    kind, data = block
    if kind == "images":          # scan pages: har page ke aage uska number, phir inlineData (image/webp)
        parts = []
        for number, b64 in data:
            parts.append({"text": f"[Book page {number}]"})
            parts.append({"inlineData": {"mimeType": "image/webp", "data": b64}})
    else:
        parts = [{"text": data} if kind == "text" else {"inlineData": {"mimeType": "application/pdf", "data": data}}]
    body = {
        "systemInstruction": {"parts": [{"text": system or SYSTEM}]},
        "contents": [{"role": "user", "parts": [*parts, {"text": ask}]}],
        "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 8000, "temperature": 0.2},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode(errors="replace")[:4000]
        except Exception:
            pass
        kind = _http_kind(e.code, detail)
        log.warning("Gemini error %s: %s", e.code, _scrub(detail[:300]))   # provider ka matn sirf log mein
        lead = "Is school ki apni Gemini key qabool nahi hui." if kind == "bad_key" and own_key else ""
        raise ai_error(kind, retryable=kind in ("rate", "server"), lead=lead)
    um = res.get("usageMetadata") or {}
    aiusage.record("gemini", settings.GEMINI_MODEL, um.get("promptTokenCount", 0),
                   (um.get("candidatesTokenCount") or 0) + (um.get("thoughtsTokenCount") or 0))
    cands = res.get("candidates") or []
    if not cands:
        log.warning("Gemini khali jawab: %s", _scrub(str(res.get("promptFeedback", ""))[:150]))
        raise ai_error("empty", retryable=True)
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))


def _call_ai(block, ask, system=None):
    """Provider switch. Har ghalti AIError ban kar aati hai (retryable ya nahi)."""
    try:
        keys, own_key = _gemini_keys()
        if settings.AI_PROVIDER == "gemini" or own_key:      # school ki apni Gemini key ho to Gemini hi chalega
            return _call_gemini_keys(block, ask, system, keys, own_key)
        return _call_anthropic(block, ask, system)
    except AIError:
        raise
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError):
        raise ai_error("network", retryable=True)
    except ImportError:
        log.error("anthropic package install nahi hai: pip install anthropic")
        raise AIError(errors.AI_SETUP)
    except Exception as e:
        status = getattr(e, "status_code", None)
        log.warning("AI call nakam: %s", _scrub(repr(e))[:300])
        if status:
            kind = _http_kind(status, str(e))
            raise ai_error(kind, retryable=kind in ("rate", "server"))
        if any(w in type(e).__name__ for w in ("Connection", "Timeout")):
            raise ai_error("network", retryable=True)
        raise AIError("AI se jawab lene mein masla aaya.", retryable=True)


# ---------------- parsing and validation ----------------
def parse_questions(raw):
    """AI ke jawab se questions ki list. Kharab JSON ho to bahari braces nikal kar theek karne ki koshish."""
    raw = (raw or "").strip()
    data = None
    for a, b in (("{", "}"), ("[", "]")):
        i, j = raw.find(a), raw.rfind(b)
        if i != -1 and j > i:
            try:
                data = json.loads(raw[i:j + 1])
                break
            except ValueError:
                continue
    if isinstance(data, dict):
        data = data.get("questions")
    if not isinstance(data, list):
        raise ai_error("bad_json", retryable=True)
    return data


# Jin sawalon ka matlab sirf kitab ya page dekh kar samajh aata hai, woh paper mein kaam nahi aate.
_BAD_REF = re.compile(
    r"\b(?:on|in|at|see|from)\s+(?:the\s+)?pages?\s*\d+|\bpages?\s*(?:no\.?|number)?\s*\d+\b|\bpp?\.\s*\d+"
    r"|\baccording to (?:the )?(?:given |above |following )?(?:passage|text|paragraph|extract)\b"
    r"|\b(?:the )?(?:above|given|following) (?:passage|paragraph|extract|text)\b"
    r"|\b(?:figure|fig\.?|diagram|picture|image|graph|chart|map)\s*(?:no\.?\s*)?\d+\b"
    r"|\bas shown in (?:the )?(?:figure|diagram|picture|image|graph|chart|map)\b"
    r"|صفحہ\s*(?:نمبر)?\s*[\d۰-۹]+|مذکورہ (?:بالا )?(?:عبارت|پیراگراف)|دی گئی عبارت", re.I)
# Options jo doosre options par depend karte hain (shuffle par ghalat ho jate hain).
_BAD_OPTION = re.compile(
    r"\b(?:all|none|both)\s+of\s+(?:the\s+)?(?:above|these)\b|\b(?:all|none)\s+(?:the\s+)?above\b"
    r"|\bboth\s+[a-d]\s*(?:and|&)\s*[a-d]\b|\b[a-d]\s+and\s+[a-d]\s+both\b|\babove\s+all\b"
    r"|ان میں سے کوئی نہیں|مندرجہ بالا (?:سب|تمام)|مذکورہ بالا (?:سب|تمام)|سب درست|تمام درست|اوپر کے (?:سب|تمام)", re.I)

MIN_TEXT = 8            # is se chhota sawal adhoora hota hai
MIN_ANSWER = {"SHORT": 8, "LONG": 20}      # jawab/key points khali ya ek lafz ka nahi hona chahiye
MAX_OPTION = 300        # Question.option_* ki had; us se lamba option katne se kharab ho jata


def _grounded(evidence, source):
    """AI ka diya hua 'evidence' jumla waqai in pages mein hai? Lafz ginte hain (kharabi-e-text se bachne ke liye narm jaanch)."""
    toks = re.findall(r"\w+", evidence.lower())
    if len(toks) < 3:
        return True                          # itna chhota ke parkha nahi ja sakta
    have = set(re.findall(r"\w+", source.lower()))
    return sum(t in have for t in toks) / len(toks) >= 0.6


def normalize_question(q, source=None):
    """AI ka ek item -> hamara dict, ya None agar sawal kaam ka na ho (kharab MCQ, khali text, adhoora, page ka hawala).
    source: in pages ka text (ho to evidence jumla us mein dhoondha jata hai; jhoota/banaya hua evidence reject)."""
    if not isinstance(q, dict):
        return None
    qtype = str(q.get("type", "")).strip().upper()
    if qtype not in TYPES:
        return None
    text = str(q.get("text", "")).strip()
    if len(text) < MIN_TEXT or _BAD_REF.search(text):
        return None
    opts, correct = {}, ""
    if qtype == "MCQ":
        raw_opts = q.get("options")
        if isinstance(raw_opts, list):
            raw_opts = dict(zip("ABCD", raw_opts))
        if not isinstance(raw_opts, dict):
            return None
        opts = {str(k).strip().upper(): str(v).strip() for k, v in raw_opts.items()
                if str(k).strip().upper() in ("A", "B", "C", "D") and str(v).strip()}
        correct = str(q.get("correct", "")).strip().upper()[:1]
        if len(opts) != 4 or correct not in opts:
            return None
        if len({v.lower() for v in opts.values()}) != 4:      # ek jaise options
            return None
        if any(len(v) > MAX_OPTION or _BAD_OPTION.search(v) or _BAD_REF.search(v) for v in opts.values()):
            return None
        if any(_norm_text(v) == _norm_text(text) for v in opts.values()):    # option hi sawal ho
            return None
    else:
        opts, correct = {}, ""
    answer = str(q.get("answer", "") or "").strip()
    if qtype in MIN_ANSWER and len(answer) < MIN_ANSWER[qtype]:      # teacher ko marking ke liye jawab chahiye
        return None
    evidence = str(q.get("evidence", "") or "").strip()
    if source and evidence and not _grounded(evidence, source):      # kitab mein hai hi nahi
        return None
    diff = str(q.get("difficulty", "")).strip().upper()[:1]
    return {"qtype": qtype, "text": text, "options": opts, "correct": correct,
            "answer": answer,
            "difficulty": diff if diff in ("E", "M", "H") else "M"}


def _norm_text(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t.lower())).strip()


def is_duplicate(text, seen):
    """seen: pehle wale normalised texts ki list. Bilkul same ya bohat milta julta (ratio > 0.85) ho to True."""
    n = _norm_text(text)
    for s in seen:
        if n == s:
            return True
        m = difflib.SequenceMatcher(None, n, s)
        if m.real_quick_ratio() > 0.85 and m.quick_ratio() > 0.85 and m.ratio() > 0.85:
            return True
    return False


# ---------------- allocation ----------------
def allocate(total, weights):
    """total ko weights ke hisaab se baantna (largest remainder), jod bilkul total.
    Jab total >= len(weights) ho to har hissay ko kam az kam 1 milta hai.
    Jab total kam ho to sab se bare weights ko 1 milta hai."""
    n = len(weights)
    out = [0] * n
    if n == 0 or total <= 0:
        return out
    if total < n:
        order = sorted(range(n), key=lambda i: (-weights[i], i))
        for i in order[:total]:
            out[i] = 1
        return out
    out = [1] * n
    left = total - n
    wsum = sum(weights) or n
    quotas = [left * (w if sum(weights) else 1) / wsum for w in weights]
    base = [int(q) for q in quotas]
    out = [o + b for o, b in zip(out, base)]
    rest = left - sum(base)
    order = sorted(range(n), key=lambda i: (-(quotas[i] - base[i]), -weights[i], i))
    for i in order[:rest]:
        out[i] += 1
    return out


def build_plan(ranges, counts, existing=None, chunk_size=None):
    """ranges: params["ranges"]; counts: {"MCQ":n,...}; existing: {(chapter_id, type): kitne ban chuke}.
    Return (targets, tasks).
    targets[ri][type] = chapter ka hissa; tasks = chunk-wise kaam [{ri, start, end, need{}}]."""
    chunk_size = chunk_size or settings.PAGES_PER_CHUNK
    existing = existing or {}
    weights = [max(1, r["end"] - r["start"] + 1) for r in ranges]
    targets = [dict.fromkeys(TYPES, 0) for _ in ranges]
    for t in TYPES:
        for ri, share in enumerate(allocate(int(counts.get(t, 0) or 0), weights)):
            targets[ri][t] = share
    tasks = []
    for ri, r in enumerate(ranges):
        need = {t: max(0, targets[ri][t] - existing.get((r.get("chapter_id"), t), 0)) for t in TYPES}
        chunks = list(_chunks(r["start"], r["end"], chunk_size))
        cw = [e - s + 1 for s, e in chunks]
        per_chunk = {t: allocate(need[t], cw) for t in TYPES}
        for ci, (s, e) in enumerate(chunks):
            share = {t: per_chunk[t][ci] for t in TYPES}
            if any(share.values()):
                tasks.append({"ri": ri, "start": s, "end": e, "need": share})
    return targets, tasks


# ---------------- job state helpers ----------------
_LOCK = threading.Lock()
_RUNNING = set()          # is process mein chalte hue job ids


def _upd(job_id, **kw):
    from .models import GenerationJob
    GenerationJob.objects.filter(pk=job_id).update(**kw)


def _scrub(msg):
    """Error message se API keys hata do (kabhi screen ya log par na aayen)."""
    from .logfilters import redact
    return redact(msg)


def _push(job_id, event):
    """Job khatam hone par teacher ko push (T11). Kabhi exception nahi uthata, kabhi job ko nahi rokta."""
    try:
        from . import teacher_push
        teacher_push.notify_job_event(job_id, event)
    except Exception as e:
        log.warning("job push nahi gayi: %s", type(e).__name__)


def _check_stop(job_id):
    """Har call se pehle: cancel dabaya gaya, time poora hua ya job pehle hi band ho gayi to JobStopped."""
    from .models import GenerationJob
    row = GenerationJob.objects.filter(pk=job_id).values("status", "cancel_requested", "started").first()
    if not row or row["status"] != GenerationJob.RUNNING:
        raise JobStopped()
    if row["cancel_requested"]:
        raise JobStopped()
    limit = timedelta(minutes=settings.JOB_TIMEOUT_MINUTES)
    if row["started"] and timezone.now() - row["started"] > limit:
        _upd(job_id, status=GenerationJob.FAILED, finished=timezone.now(), cancel_requested=True,
             message=f"Kaam {settings.JOB_TIMEOUT_MINUTES} minute se zyada chala, is liye roka gaya. "
                     "Jo sawal ban chuke hain woh mehfooz hain. 'Dobara koshish' dabayein.")
        _push(job_id, "failed")
        raise JobStopped()


def refresh_job_state(job):
    """Page kholne par: bohat purani ya server restart se ruki hui 'running' job ko failed dikhao."""
    from .models import GenerationJob
    if job.status != GenerationJob.RUNNING:
        return job
    reason = None
    if job.started and timezone.now() - job.started > timedelta(minutes=settings.JOB_TIMEOUT_MINUTES):
        reason = (f"Kaam {settings.JOB_TIMEOUT_MINUTES} minute se zyada chala, is liye failed mana gaya. "
                  "Jo sawal ban chuke hain woh mehfooz hain. 'Dobara koshish' dabayein.")
    elif not getattr(settings, "USE_CELERY", False) and job.pk not in _RUNNING:
        # (Celery mode mein job doosre process mein chalti hai, is liye _RUNNING yahan kuch nahi batata.)
        reason = ("Server dobara chalne ki wajah se kaam beech mein ruk gaya. "
                  "Jo sawal ban chuke hain woh mehfooz hain. 'Dobara koshish' dabayein.")
    if reason:
        _upd(job.pk, status=GenerationJob.FAILED, message=reason, finished=timezone.now(), cancel_requested=True)
        job.refresh_from_db()
    return job


def _close_thread_connections():
    """Thread/worker khatam hone par uske DB connections band karo.
    Agar connection kisi transaction (atomic block) ke andar hai (jaise tests mein, jab job usi thread mein chalti hai)
    to band nahi karte: MySQL par isse transaction kharab ho jati hai (TransactionManagementError)."""
    for conn in connections.all():
        if not conn.in_atomic_block:
            conn.close()


def start_job(job_id, run_async=True):
    """Job shuru (ya dobara shuru) karo. False agar job pehle se chal rahi hai ya shuru nahi ho sakti."""
    from .models import GenerationJob
    if run_async and getattr(settings, "USE_CELERY", False):
        return _enqueue_job(job_id)
    with _LOCK:
        if job_id in _RUNNING:
            return False
        n = GenerationJob.objects.filter(
            pk=job_id, status__in=[GenerationJob.QUEUED, GenerationJob.FAILED, GenerationJob.CANCELLED]
        ).update(status=GenerationJob.RUNNING, cancel_requested=False, started=timezone.now(), finished=None,
                 message="Shuru ho raha hai...", done_steps=0, total_steps=0)
        if not n:
            return False
        _RUNNING.add(job_id)
    if run_async:
        threading.Thread(target=_thread_main, args=(job_id,), daemon=True).start()
    else:
        _thread_main(job_id)
    return True


def _enqueue_job(job_id):
    """Celery mode: job ko line (queue) mein daalo. Asal kaam worker karta hai (run_queued_job).
    False agar job pehle se chal rahi hai ya khatam ho chuki hai."""
    from .models import GenerationJob
    n = GenerationJob.objects.filter(
        pk=job_id, status__in=[GenerationJob.QUEUED, GenerationJob.FAILED, GenerationJob.CANCELLED]
    ).update(status=GenerationJob.QUEUED, cancel_requested=False, started=None, finished=None,
             message="Line mein hai, worker ka intezar...", done_steps=0, total_steps=0)
    if not n:
        return False
    try:
        from .tasks import run_generation_task
        run_generation_task.apply_async(args=[job_id], retry=True,
                                        retry_policy={"max_retries": 2, "interval_start": 0.5, "interval_step": 0.5})
    except Exception as e:                      # Redis band ho ya celery install na ho: job ko saaf message ke saath fail karo
        log.error("Job %s line mein nahi daali ja saki: %s", job_id, _scrub(repr(e)))
        _upd(job_id, status=GenerationJob.FAILED, finished=timezone.now(),
             message="Kaam ki line (Redis) se rabta nahi ho saka. Admin se kahein ke Redis aur worker chalayein, "
                     "phir 'Dobara koshish' dabayein.")
    return True


def run_queued_job(job_id, redelivered=False):
    """Worker ke andar: job ko QUEUED se RUNNING karo (ek hi worker kamyab hota hai) aur chalao.
    redelivered=True: pichla worker beech mein mar gaya tha, RUNNING job wahin se dobara uthao
    (jo sawal ban chuke hain unhein run_generation dobara nahi banata)."""
    from .models import GenerationJob
    claim = GenerationJob.objects.filter(pk=job_id, status=GenerationJob.QUEUED).update(
        status=GenerationJob.RUNNING, cancel_requested=False, started=timezone.now(), finished=None,
        message="Shuru ho raha hai...", done_steps=0, total_steps=0)
    if not claim and redelivered:
        claim = GenerationJob.objects.filter(pk=job_id, status=GenerationJob.RUNNING, cancel_requested=False).update(
            started=timezone.now(), message="Worker dobara shuru hua, kaam jaari hai...")
    if not claim:
        return False                            # cancel ho gayi, pehle hi chal rahi hai ya khatam: kuch na karo
    try:
        run_generation(job_id)
    finally:
        _close_thread_connections()
    return True


def _thread_main(job_id):
    try:
        run_generation(job_id)
    finally:
        with _LOCK:
            _RUNNING.discard(job_id)
        _close_thread_connections()      # thread ke apne DB connections band


# ---------------- the engine ----------------
def _call_with_retry(block, ask, check=None, pause=True):
    """Ek AI call: AI_MAX_RETRIES koshishen, backoff ke saath. check() har koshish se pehle (cancel jaanchne ke liye)."""
    last = None
    for attempt in range(max(1, settings.AI_MAX_RETRIES)):
        if check:
            check()
        try:
            items = parse_questions(_call_ai(block, ask))
            if pause:
                time.sleep(settings.AI_CALL_DELAY)
            return items
        except AIError as e:
            last = e
            if not e.retryable:
                raise
            if attempt < settings.AI_MAX_RETRIES - 1:
                time.sleep(max(settings.AI_CALL_DELAY, 1) * (2 ** attempt) * 2)
    if getattr(last, "kind", "") in ("rate", "network", "server"):
        raise last
    raise AIError(f"AI ne {settings.AI_MAX_RETRIES} dafa koshish par bhi theek jawab nahi diya. {_scrub(last)}",
                  kind=getattr(last, "kind", ""))


def _ai_questions(job_id, block, ask):
    """Job ke andar ek call: har koshish se pehle cancel check, baad mein AI_CALL_DELAY sleep."""
    return _call_with_retry(block, ask, check=lambda: _check_stop(job_id))


def regenerate_question(q):
    """Ek sawal ki jagah naya sawal; AI ka kharcha is sawal ke owner ke school ke naam likha jata hai."""
    from .access import school_of
    try:
        with transaction.atomic():
            school_id = school_of(q.owner).pk
    except Exception:
        school_id = None
    with aiusage.context(school_id=school_id, user_id=q.owner_id, job_id=q.generation_id, kind="regenerate"):
        return _regenerate_question(q)


def _regenerate_question(q):
    """Ek sawal ki jagah naya sawal (isi chapter ke pages se, wohi qisam aur marks). q usi record mein badal jata hai."""
    from .models import Question
    book = q.book
    if not book:
        raise AIError("Is sawal ki kitab maujood nahi, is liye naya sawal nahi ban sakta.")
    params = (q.generation.params if q.generation_id else None) or {}
    src = _open_source(book)                          # PDF ya scan
    n_pages = src.page_count
    size = settings.PAGES_PER_CHUNK
    m = re.match(r"^(\d+)-(\d+)$", q.source_pages or "")
    if m:
        s, e = int(m.group(1)), int(m.group(2))
    elif q.chapter_id:
        s, e = q.chapter.start_page, q.chapter.end_page
    else:
        s, e = 1, n_pages
    s = min(max(s, 1), n_pages)
    e = min(max(e, s), n_pages, s + size - 1)
    others = list(Question.objects.filter(book=book, chapter_id=q.chapter_id, qtype=q.qtype)
                  .exclude(pk=q.pk).order_by("-id").values_list("text", flat=True)[:60])
    avoid = others + [q.text]
    seen = [_norm_text(t) for t in avoid]
    need = dict.fromkeys(TYPES, 0)
    need[q.qtype] = 1
    _source_call(src.check, [{"start": s, "end": e}])
    block = _source_call(src.block, s, e)
    source = pagesource.source_text(block)
    ask = _make_ask(need, s, e, q.chapter.title if q.chapter_id else "",
                    params.get("language", "same"), params.get("difficulty", "mixed"), avoid=avoid)
    for _ in range(2):
        for raw in _call_with_retry(block, ask, pause=False):
            n = normalize_question(raw, source)
            if n and n["qtype"] == q.qtype and not is_duplicate(n["text"], seen):
                o = n["options"]
                q.text, q.correct, q.answer_note, q.difficulty = n["text"], n["correct"], n["answer"], n["difficulty"]
                q.option_a, q.option_b = o.get("A", "")[:300], o.get("B", "")[:300]
                q.option_c, q.option_d = o.get("C", "")[:300], o.get("D", "")[:300]
                q.source_pages, q.approved = f"{s}-{e}", False
                q.save()
                return q
    raise AIError("AI naya alag sawal nahi bana saka. Dobara koshish karein.")


def _make_ask(need, s, e, title, language, difficulty, avoid=None):
    diff = "a mix of easy, medium and hard" if difficulty == "mixed" else difficulty
    ask = (f"Create exactly {need['MCQ']} MCQ, {need['SHORT']} SHORT and {need['LONG']} LONG questions "
           f"from these pages (pages {s}-{e}" + (f", chapter: {title}" if title else "") + f"). "
           f"Difficulty: {diff}. {LANG.get(language, LANG['same'])} "
           "Do not create any other number of questions. Return JSON only.")
    if avoid:
        ask += "\nThese questions already exist. Do NOT repeat or rephrase them:\n" + "\n".join(f"- {t[:90]}" for t in avoid[-40:])
    elif avoid is not None:      # top-up, lekin abhi tak koi sawal save nahi hua (sab kharab nikle)
        ask += "\nThis is a retry because the earlier questions were unusable. Do NOT repeat any earlier question; follow the JSON format exactly."
    return ask


def run_generation(job_id):
    """Job chalao; AI ka kharcha job ke owner ke school ke naam likha jata hai (aiusage)."""
    from .access import school_of
    from .models import GenerationJob
    job = GenerationJob.objects.select_related("owner").filter(pk=job_id).first()
    try:
        with transaction.atomic():
            school_id = school_of(job.owner).pk if job else None
    except Exception:
        school_id = None
    with aiusage.context(school_id=school_id, user_id=job.owner_id if job else None, job_id=job_id, kind="generate"):
        return _run_generation(job_id)


def _run_generation(job_id):
    """Poori job chalao (background thread mein). Har call ke baad job update hoti hai, sawal foran save hote hain."""
    from .models import GenerationJob, Question, Chapter
    job = GenerationJob.objects.select_related("book", "owner").get(pk=job_id)
    try:
        _run(job, Question, Chapter)
    except JobStopped:
        row = GenerationJob.objects.filter(pk=job_id).values("status").first()
        if row and row["status"] == GenerationJob.RUNNING:
            n = Question.objects.filter(generation_id=job_id).count()
            _upd(job_id, status=GenerationJob.CANCELLED, finished=timezone.now(),
                 message=f"Kaam cancel kar diya gaya. {n} sawal ban chuke the, woh review mein maujood hain.")
            _push(job_id, "cancelled")
    except AIError as e:
        n = Question.objects.filter(generation_id=job_id).count()
        extra = f" {n} sawal ban chuke hain, 'Dobara koshish' baqi sawal banayegi." if n else ""
        _upd(job_id, status=GenerationJob.FAILED, finished=timezone.now(), message=explain(e, job.owner) + extra)
        _push(job_id, "failed")
    except Exception as e:
        log.error("Generation job %s failed: %s", job_id, _scrub(repr(e)))
        _upd(job_id, status=GenerationJob.FAILED, finished=timezone.now(),
             message=errors.JOB_CRASH)
        _push(job_id, "failed")
    else:
        # job asal mein 'done' hui ho tabhi (cancel/fail ki soorat mein upar ke branch push kar chuke)
        row = GenerationJob.objects.filter(pk=job_id).values("status").first()
        if row and row["status"] == GenerationJob.DONE:
            _push(job_id, "done")


def _run(job, Question, Chapter):
    p = job.params or {}
    ranges, counts, marks = p.get("ranges") or [], p.get("counts") or {}, p.get("marks") or {}
    language, difficulty = p.get("language", "same"), p.get("difficulty", "mixed")
    if not ranges or not any(counts.get(t) for t in TYPES):
        raise AIError("Is request mein sawal ya kitab ka hissa nahi hai.")

    # pehle ban chuke sawal (Retry par): dobara nahi banenge
    have = {}
    seen, texts_by_ri = [], {}
    rid_to_ri = {r.get("chapter_id"): i for i, r in enumerate(ranges)}
    for q in Question.objects.filter(generation=job).values("chapter_id", "qtype", "text"):
        key = (q["chapter_id"], q["qtype"])
        have[key] = have.get(key, 0) + 1
        seen.append(_norm_text(q["text"]))
        texts_by_ri.setdefault(rid_to_ri.get(q["chapter_id"], 0), []).append(q["text"])

    targets, tasks = build_plan(ranges, counts, have)
    total_steps = len(tasks)
    _upd(job.pk, total_steps=max(total_steps, 1), done_steps=0,
         message="Kitab ke pages parh raha hoon..." if tasks else "Topup check ho raha hai...")
    src = _open_source(job.book)                      # PDF ya scan pages
    if tasks:
        _source_call(src.check, ranges)               # dhundla page ho to AI ka kharcha kiye baghair ruk jao

    chapter_objs = {c.pk: c for c in Chapter.objects.filter(book=job.book)}
    done = 0

    subject = job.book.subject_for(job.owner)

    def save(items, ri, s, e, need, source=None):
        """Naye sawal dedupe/validate karke save karo; har type ke sirf 'need' tak. Return kitne save hue."""
        r = ranges[ri]
        got = dict.fromkeys(TYPES, 0)
        rows = []
        for raw in items:
            q = normalize_question(raw, source)
            if not q or got[q["qtype"]] >= need.get(q["qtype"], 0):
                continue
            if is_duplicate(q["text"], seen):
                continue
            seen.append(_norm_text(q["text"]))
            texts_by_ri.setdefault(ri, []).append(q["text"])
            got[q["qtype"]] += 1
            o = q["options"]
            rows.append(Question(
                owner=job.owner, subject=subject, book=job.book,
                chapter=chapter_objs.get(r.get("chapter_id")), generation=job, approved=False,
                qtype=q["qtype"], text=q["text"], correct=q["correct"], answer_note=q["answer"],
                option_a=o.get("A", "")[:300], option_b=o.get("B", "")[:300],
                option_c=o.get("C", "")[:300], option_d=o.get("D", "")[:300],
                marks=int(marks.get(q["qtype"]) or 1),      # marks teacher ke, AI ke nahi
                difficulty=q["difficulty"], source_pages=f"{s}-{e}"))
        Question.objects.bulk_create(rows)
        for t, n in got.items():
            key = (r.get("chapter_id"), t)
            have[key] = have.get(key, 0) + n
        return sum(got.values())

    for t in tasks:
        r = ranges[t["ri"]]
        _upd(job.pk, message=f"{r['title']}: pages {t['start']}-{t['end']} se sawal ban rahe hain...")
        _check_stop(job.pk)
        block = _source_call(src.block, t["start"], t["end"])
        items = _ai_questions(job.pk, block,
                              _make_ask(t["need"], t["start"], t["end"], r["title"], language, difficulty))
        save(items, t["ri"], t["start"], t["end"], t["need"], pagesource.source_text(block))
        done += 1
        _upd(job.pk, done_steps=done)

    def shortage(ri):
        cid = ranges[ri].get("chapter_id")
        return {t: max(0, targets[ri][t] - have.get((cid, t), 0)) for t in TYPES}

    def spare(n):
        """Reject hone wale sawalon ki bharpai: thode ziyada maangte hain; save sirf zaroorat tak hota hai."""
        return n + min(5, max(1, (n + 1) // 2)) if n else 0

    keys = {r.get("chapter_id") for r in ranges}

    def total_lacking():
        return {t: max(0, int(counts.get(t, 0) or 0) - sum(have.get((k, t), 0) for k in keys)) for t in TYPES}

    # kami poori karna: har chapter ke liye ziyada se ziyada AI_TOPUP_CALLS calls
    for ri, r in enumerate(ranges):
        chunks = list(_chunks(r["start"], r["end"], settings.PAGES_PER_CHUNK))
        for attempt in range(settings.AI_TOPUP_CALLS):
            need = shortage(ri)
            if not any(need.values()):
                break
            s, e = chunks[attempt % len(chunks)]
            total_steps += 1
            _upd(job.pk, total_steps=total_steps, message=f"{r['title']}: kami poori kar raha hoon...")
            block = _source_call(src.block, s, e)
            items = _ai_questions(job.pk, block, _make_ask({t: spare(n) for t, n in need.items()}, s, e, r["title"],
                                                           language, difficulty, avoid=texts_by_ri.get(ri, [])))
            save(items, ri, s, e, need, pagesource.source_text(block))
            done += 1
            _upd(job.pk, done_steps=done)

    # Phir bhi kami ho (kisi chapter se kam sawal nikle): baqi chune hue chapters se poori karo, taake paper mukammal bane
    if len(ranges) > 1:
        order = sorted(range(len(ranges)), key=lambda i: -(ranges[i]["end"] - ranges[i]["start"]))
        for attempt in range(settings.AI_TOPUP_CALLS):
            need = total_lacking()
            if not any(need.values()):
                break
            ri = order[attempt % len(order)]
            r = ranges[ri]
            chunks = list(_chunks(r["start"], r["end"], settings.PAGES_PER_CHUNK))
            s, e = chunks[(attempt // len(order)) % len(chunks)]
            total_steps += 1
            _upd(job.pk, total_steps=total_steps, message="Baqi sawal doosre chapters se poore kar raha hoon...")
            block = _source_call(src.block, s, e)
            items = _ai_questions(job.pk, block, _make_ask({t: spare(n) for t, n in need.items()}, s, e, r["title"],
                                                           language, difficulty, avoid=texts_by_ri.get(ri, [])))
            save(items, ri, s, e, need, pagesource.source_text(block))
            done += 1
            _upd(job.pk, done_steps=done)

    # nateeja
    made = sum(have.get((k, t), 0) for k in keys for t in TYPES)
    wanted = sum(int(counts.get(t, 0) or 0) for t in TYPES)
    lacking = total_lacking()
    if made == 0:
        raise AIError("AI se koi sawal nahi ban saka. Dobara koshish karein ya chhota hissa chunein.")
    if sum(lacking.values()):
        parts = ", ".join(f"{t} {n}" for t, n in lacking.items() if n)
        msg = (f"{wanted} mein se {made} sawal ban sake. Kami: {parts}. "
               "Yeh AI se nahi ban sake; review mein jaa kar naye sawal banwa sakte hain.")
    else:
        msg = f"Tamam {made} sawal ban gaye. Ab review karein."
    _upd(job.pk, status="done", finished=timezone.now(), done_steps=total_steps, total_steps=total_steps, message=msg)


# ---------------- chapters ----------------
TOC_SYSTEM = """You read the table of contents of a school book. Reply with ONE JSON object and nothing else:
{"chapters":[{"title":"...","printed_start_page":12}]}
List only the real chapters / units / lessons, in book order. Skip preface, foreword, index, answers, glossary and similar.
Use the page numbers printed in the contents list. Keep each title short and in the book's own language."""


def _ranges_from_starts(starts, page_count):
    """[(start_page, title)] -> [{"title","start","end"}], end = agle chapter se pehle ka page."""
    seen, clean = set(), []
    for page, title in sorted(starts, key=lambda x: x[0]):
        if 1 <= page <= page_count and page not in seen and title:
            seen.add(page)
            clean.append((page, title.strip()[:200]))
    out = []
    for i, (page, title) in enumerate(clean):
        end = clean[i + 1][0] - 1 if i + 1 < len(clean) else page_count
        out.append({"title": title, "start": page, "end": end})
    return out


def _outline_level(items):
    """Outline ki woh sab se oopar wali satah chunna jis me kam az kam 3 entries hon."""
    entries = [i for i in items if not isinstance(i, list)]
    if len(entries) >= 3:
        return items
    for i in items:
        if isinstance(i, list) and len([x for x in i if not isinstance(x, list)]) >= 2:
            return _outline_level(i)
    return items


def chapters_from_outline(reader, page_count):
    """PDF ke bookmarks se chapters. Bookmarks na hon to []."""
    try:
        outline = reader.outline
    except Exception:
        return []
    if not outline:
        return []
    starts = []
    for item in _outline_level(outline):
        if isinstance(item, list):
            continue
        try:
            page = reader.get_destination_page_number(item) + 1
        except Exception:
            continue
        starts.append((page, str(getattr(item, "title", "") or "")))
    return _ranges_from_starts(starts, page_count)


def chapters_from_toc_items(items, page_count, first_page_pdf=1):
    """AI ki fehrist [{"title","printed_start_page"}] -> PDF page numbers.
    first_page_pdf: kitab ka chhapa hua page 1 PDF ka kaun sa page hai."""
    starts = []
    for it in items or []:
        try:
            printed = int(str(it.get("printed_start_page")).strip())
        except (ValueError, TypeError, AttributeError):
            continue
        starts.append((printed + int(first_page_pdf) - 1, str(it.get("title", ""))))
    return _ranges_from_starts(starts, page_count)


def detect_chapters(book, first_page_pdf=1, user=None):
    """Chapters dhoondo: pehle PDF bookmarks, phir AI se fehrist. Return (list, source). Kabhi crash nahi karta.
    AI ki key aur kharcha 'user' (maangne wale) ke school ka; global book mein uploader ka nahi."""
    if book.source == book.SCAN:                      # scan mein bookmarks nahi hote: seedha fehrist ke pages AI ko
        return _detect_from_scan(book, first_page_pdf, user)
    try:
        reader = PdfReader(book.file.path)
        n = len(reader.pages)
    except Exception:
        return [], ""
    found = chapters_from_outline(reader, n)
    if found:
        return found, "outline"
    try:
        from .access import school_of
        who = user or book.owner
        try:
            sid = school_of(who).pk
        except Exception:
            sid = None
        with aiusage.context(school_id=sid, user_id=who.pk, kind="generate"):
            raw = _call_ai(_content_block(reader, 1, min(10, n)),
                           "Extract the chapter list from the table of contents. Return JSON only.", system=TOC_SYSTEM)
        a, b = raw.find("{"), raw.rfind("}")
        items = json.loads(raw[a:b + 1]).get("chapters", [])
    except Exception:
        return [], ""
    return chapters_from_toc_items(items, n, first_page_pdf), "toc"


def _detect_from_scan(book, first_page, user=None):
    """Scan book ki fehrist (shuru ke 5 pages) AI se parho; first_page = chhape hue page 1 ka scan page number. Kabhi crash nahi karta: [] ya (list, "toc").
    Dhundle fehrist ke pages par andaza nahi lagate: [] lautate hain (teacher chapters khud likh sakta hai)."""
    try:
        src = pagesource.ScanSource(book)
        n = src.page_count
        if n < 1:
            return [], ""
        first = min(max(int(first_page or 1), 1), n)      # kitab ka chhapa hua page 1 scan ka kaun sa page hai
        block = src.toc_block(n)                           # fehrist shuru ke pages mein hoti hai
        from .access import school_of
        who = user or book.owner
        try:
            sid = school_of(who).pk
        except Exception:
            sid = None
        with aiusage.context(school_id=sid, user_id=who.pk, kind="generate"):
            raw = _call_ai(block, "Extract the chapter list from the table of contents. Return JSON only.",
                           system=TOC_SYSTEM)
        a, b = raw.find("{"), raw.rfind("}")
        items = json.loads(raw[a:b + 1]).get("chapters", [])
    except Exception:
        return [], ""
    return chapters_from_toc_items(items, n, first), "toc"


# ---------------- generation scope ----------------
def resolve_scope(chapters, page_count, scope, selected_ids=(), page_from=None, page_to=None):
    """Teacher ne kitab ka kaun sa hissa chuna? Return (ranges, error).
    chapters: [{"id","title","start","end"}] (order me). ranges: [{"chapter_id","title","start","end"}].
    Aadha = chapters ki tadad ka aadha (pehla aadha me bara hissa); chapters na hon to pages ka aadha."""
    def rng(c):
        return {"chapter_id": c["id"], "title": c["title"], "start": c["start"], "end": c["end"]}

    def pages(s, e):
        return [{"chapter_id": None, "title": f"Pages {s}-{e}", "start": s, "end": e}]

    if page_count < 1:
        return [], "Kitab ke pages nahi mile."
    if scope == "pages":
        if page_from is None or page_to is None:
            return [], "Page range likhein (se aur tak)."
        if page_from < 1 or page_to > page_count or page_from > page_to:
            return [], f"Page range 1 se {page_count} ke darmiyan honi chahiye (se <= tak)."
        return pages(page_from, page_to), None
    if scope == "selected":
        if not chapters:
            return [], "Is kitab ke chapters nahi hain. Pehle chapters set karein ya page range chunein."
        ids = {int(i) for i in selected_ids}
        chosen = [c for c in chapters if c["id"] in ids]
        if not chosen:
            return [], "Kam az kam ek chapter select karein."
        return [rng(c) for c in chosen], None
    if scope not in ("whole", "first_half", "second_half"):
        return [], "Kitab ka hissa chunein."
    if chapters:
        cut = (len(chapters) + 1) // 2
        part = {"whole": chapters, "first_half": chapters[:cut], "second_half": chapters[cut:]}[scope]
        if not part:
            return [], "Is kitab me sirf 1 chapter hai, to 'doosra aadha' khali hai. 'Poori kitab' chunein."
        return [rng(c) for c in part], None
    cut = (page_count + 1) // 2
    if scope == "whole":
        return pages(1, page_count), None
    if scope == "first_half":
        return pages(1, cut), None
    if cut + 1 > page_count:
        return [], "Kitab me sirf 1 page hai, 'doosra aadha' khali hai."
    return pages(cut + 1, page_count), None
