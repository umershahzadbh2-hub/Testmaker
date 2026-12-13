"""Question bank ki Excel (.xlsx) / CSV import aur export.

Yeh module Django ke baghair chalta hai (sirf parse, jaanch aur file banana). Database mein save karna
quiz/qbank.py ka kaam hai. Is liye ise alag se test karna aasaan hai.

Columns (header ka naam kisi bhi case mein, aur neeche ke alias bhi chalte hain):
  subject, type, question, option_a, option_b, option_c, option_d, correct, answer, marks, difficulty
"""
import csv
import io
import re

MAX_ROWS = 2000                       # ek file mein zyada se zyada sawal
MAX_BYTES = 5 * 1024 * 1024           # file ka size (settings.MAX_IMPORT_MB se bhi rokta hai)

COLUMNS = ["subject", "type", "question", "option_a", "option_b", "option_c", "option_d",
           "correct", "answer", "marks", "difficulty"]
HEADERS = {                            # export mein dikhne wale naam
    "subject": "Subject", "type": "Type", "question": "Question", "option_a": "Option A", "option_b": "Option B",
    "option_c": "Option C", "option_d": "Option D", "correct": "Correct", "answer": "Answer / Key points",
    "marks": "Marks", "difficulty": "Difficulty",
}
_ALIASES = {
    "subject": {"subject", "subject name", "mazmoon"},
    "type": {"type", "qtype", "question type", "kind", "qisam"},
    "question": {"question", "text", "question text", "sawal", "q"},
    "option_a": {"option a", "option_a", "a", "opt a", "opta"},
    "option_b": {"option b", "option_b", "b", "opt b", "optb"},
    "option_c": {"option c", "option_c", "c", "opt c", "optc"},
    "option_d": {"option d", "option_d", "d", "opt d", "optd"},
    "correct": {"correct", "correct option", "correct answer", "right", "sahi jawab", "key"},
    "answer": {"answer", "answer / key points", "answer_note", "model answer", "key points", "jawab", "notes"},
    "marks": {"marks", "mark", "number", "points", "score"},
    "difficulty": {"difficulty", "level", "mushkil"},
}
_HEADER_LOOKUP = {alias: col for col, names in _ALIASES.items() for alias in names}

TYPE_NAMES = {"mcq": "MCQ", "mcqs": "MCQ", "multiple choice": "MCQ", "objective": "MCQ",
              "short": "SHORT", "short answer": "SHORT", "short question": "SHORT", "short questions": "SHORT",
              "long": "LONG", "long answer": "LONG", "long question": "LONG", "long questions": "LONG",
              "essay": "LONG"}
LEVEL_NAMES = {"e": "E", "easy": "E", "m": "M", "medium": "M", "mid": "M", "h": "H", "hard": "H", "difficult": "H"}
DEFAULT_MARKS = {"MCQ": 1, "SHORT": 2, "LONG": 5}       # marks khali ho to

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


class ImportFileError(Exception):
    """Poori file hi na parhi ja sake (galat format, bohat bari, header nahi): saaf Roman Urdu message."""


# ------------------------------------------------------------------ formula injection
def _escape(value):
    """Excel mein khulne par '=cmd...' formula na ban jaye: aise text ke aage ' laga do."""
    s = "" if value is None else str(value)
    return "'" + s if s.startswith(_FORMULA_START) else s


def _unescape(s):
    """Export mein lagaya hua ' wapas hatao (sirf jab uske baad formula wala haraf ho)."""
    return s[1:] if len(s) > 1 and s[0] == "'" and s[1] in "=+-@\t\r" else s


# ------------------------------------------------------------------ reading
def _clean_cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)                    # Excel 5.0 -> 5
    return _unescape(str(v).strip())


def _decode(data):
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ImportFileError("File ka encoding samajh nahi aaya. Excel mein 'CSV UTF-8' ke tor par save karein.")


def _read_csv(data):
    text = _decode(data)
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    # delimiter header line se pehchano (csv.Sniffer quotes wale text par ghalat andaza lagata hai)
    delim = max(",;\t", key=lambda d: first.count(d)) if any(d in first for d in ",;\t") else ","
    return [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=delim)]


def _read_xlsx(data):
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise ImportFileError("Server par Excel ke liye openpyxl install nahi hai. CSV file istemal karein.")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ImportFileError("Excel file khul nahi saki. Yaqeen karein ke .xlsx hai (purani .xls nahi).")
    try:
        ws = wb.worksheets[0] if wb.worksheets else None
        if ws is None:
            return []
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > MAX_ROWS + 50:                 # bohat bari sheet: aage mat parho
                break
        return rows
    finally:
        wb.close()


def read_table(filename, data, max_bytes=MAX_BYTES, max_rows=MAX_ROWS):
    """File -> [(row_number, {column: text})]. row_number file ki asli line hai (header = 1).
    ImportFileError agar file hi kaam ki na ho."""
    if len(data) > max_bytes:
        raise ImportFileError(f"File bohat bari hai (zyada se zyada {max_bytes // (1024 * 1024)} MB).")
    name = (filename or "").lower()
    if name.endswith(".xlsx"):
        grid = _read_xlsx(data)
    elif name.endswith(".csv") or name.endswith(".txt"):
        grid = _read_csv(data)
    elif name.endswith(".xls"):
        raise ImportFileError("Purani .xls file nahi chalti. Excel mein 'Save As' se .xlsx ya .csv banayein.")
    else:
        raise ImportFileError("Sirf .xlsx ya .csv file upload karein.")

    # pehli (khali na hone wali) line header hai
    start = next((i for i, r in enumerate(grid) if any(_clean_cell(c) for c in r)), None)
    if start is None:
        raise ImportFileError("File khali hai.")
    header_cells = [_clean_cell(c).lower() for c in grid[start]]
    index = {}
    for pos, h in enumerate(header_cells):
        col = _HEADER_LOOKUP.get(h)
        if col and col not in index:
            index[col] = pos
    if "question" not in index:
        raise ImportFileError("Header mein 'Question' column nahi mila. Sample file download karke us jaisa banayein.")
    out = []
    for i in range(start + 1, len(grid)):
        cells = grid[i]
        rec = {col: _clean_cell(cells[pos]) if pos < len(cells) else "" for col, pos in index.items()}
        if not any(rec.values()):
            continue                                       # khali line
        out.append((i + 1, rec))
        if len(out) > max_rows:
            raise ImportFileError(f"Ek file mein zyada se zyada {max_rows} sawal ho sakte hain. File ko do hisson mein baantein.")
    if not out:
        raise ImportFileError("File mein header ke baad koi sawal nahi mila.")
    return out


# ------------------------------------------------------------------ validating one row
def _correct_letter(raw, opts):
    """'B', '(b)', 'b)', '2', ya poora option text -> 'B'. Na samajh aaye to ''."""
    s = raw.strip().strip("().").strip()
    if not s:
        return ""
    if s.upper() in ("A", "B", "C", "D"):
        return s.upper()
    if s in ("1", "2", "3", "4"):
        return "ABCD"[int(s) - 1]
    for k, v in opts.items():
        if v and v.strip().lower() == raw.strip().lower():
            return k
    return ""


def normalize_row(rec, default_marks=None):
    """Ek row ka dict -> (clean dict ya None, [error messages]). Clean dict ke keys:
    subject (naam, khali ho sakta hai), qtype, text, option_a..d, correct, answer_note, marks, difficulty."""
    errors = []
    default_marks = default_marks or DEFAULT_MARKS
    text = rec.get("question", "").strip()
    if not text:
        errors.append("Question khali hai.")
    elif len(text) > 3000:
        errors.append("Question bohat lamba hai (3000 haroof tak).")

    raw_type = rec.get("type", "").strip().lower()
    opts = {k: rec.get(f"option_{k.lower()}", "").strip() for k in "ABCD"}
    if raw_type:
        qtype = TYPE_NAMES.get(raw_type)
        if not qtype:
            errors.append(f"Type '{rec.get('type')}' samajh nahi aaya (MCQ, Short ya Long likhein).")
            qtype = ""
    else:                                                 # type na ho to options se andaza
        qtype = "MCQ" if (opts["A"] or opts["B"]) else "SHORT"

    correct = ""
    if qtype == "MCQ":
        for k, v in opts.items():
            if len(v) > 300:
                errors.append(f"Option {k} bohat lamba hai (300 haroof tak).")
        filled = {k: v for k, v in opts.items() if v}
        if not opts["A"] or not opts["B"]:
            errors.append("MCQ mein kam az kam Option A aur B zaroori hain.")
        elif len({v.lower() for v in filled.values()}) != len(filled):
            errors.append("MCQ ke options mein se kuch ek jaise hain.")
        correct = _correct_letter(rec.get("correct", ""), opts)
        if not rec.get("correct", "").strip():
            errors.append("Sahi jawab (Correct) likhein: A, B, C ya D.")
        elif not correct:
            errors.append(f"Correct '{rec.get('correct')}' samajh nahi aaya (A, B, C ya D likhein).")
        elif correct not in filled:
            errors.append(f"Correct option {correct} khali hai.")
    else:
        opts = {k: "" for k in "ABCD"}

    raw_marks = rec.get("marks", "").strip()
    if raw_marks:
        try:
            marks = int(float(raw_marks))
            if marks < 1 or marks != float(raw_marks):
                raise ValueError
            if marks > 1000:
                raise ValueError
        except (ValueError, OverflowError):
            errors.append(f"Marks '{raw_marks}' sahi nahi (1 ya zyada poora number likhein).")
            marks = 0
    else:
        marks = default_marks.get(qtype, 1)

    raw_level = rec.get("difficulty", "").strip().lower()
    if raw_level:
        level = LEVEL_NAMES.get(raw_level)
        if not level:
            errors.append(f"Difficulty '{rec.get('difficulty')}' sahi nahi (Easy, Medium ya Hard).")
            level = "M"
    else:
        level = "M"

    if errors:
        return None, errors
    return {"subject": rec.get("subject", "").strip(), "qtype": qtype, "text": text,
            "option_a": opts["A"], "option_b": opts["B"], "option_c": opts["C"], "option_d": opts["D"],
            "correct": correct, "answer_note": rec.get("answer", "").strip(),
            "marks": marks, "difficulty": level}, []


# ------------------------------------------------------------------ writing
TYPE_LABEL = {"MCQ": "MCQ", "SHORT": "Short", "LONG": "Long"}
LEVEL_LABEL = {"E": "Easy", "M": "Medium", "H": "Hard"}


def question_row(q, subject_name):
    """Question model (ya koi bhi object jis par yeh attributes hon) -> export ki ek row (list)."""
    return [subject_name, TYPE_LABEL.get(q.qtype, q.qtype), q.text, q.option_a, q.option_b, q.option_c, q.option_d,
            q.correct, q.answer_note, q.marks, LEVEL_LABEL.get(q.difficulty, q.difficulty)]


def _header_row():
    return [HEADERS[c] for c in COLUMNS]


def build_csv(rows):
    """UTF-8 (BOM ke saath, taake Excel mein Urdu theek khule). rows: list of lists."""
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow(_header_row())
    for r in rows:
        w.writerow([_escape(c) if isinstance(c, str) else c for c in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_xlsx(rows, with_help=False):
    """.xlsx bytes. with_help=True: dusri sheet mein hidayat (sample file ke liye)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Questions"
    ws.append(_header_row())
    for r in rows:
        ws.append([_escape(c) if isinstance(c, str) else c for c in r])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(vertical="center")
    widths = [16, 9, 60, 22, 22, 22, 22, 9, 45, 8, 11]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"                  # kabhi formula na samjha jaye
                cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    if with_help:
        h = wb.create_sheet("Hidayat")
        for line in HELP_LINES:
            h.append([line])
        h.column_dimensions["A"].width = 110
        h["A1"].font = Font(bold=True, size=13)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


HELP_LINES = [
    "Question Bank import: hidayat",
    "1. Sheet 'Questions' mein har sawal ek line mein likhein. Pehli line (header) na badlein.",
    "2. Zaroori column: Question. Baqi optional hain, lekin MCQ ke liye Option A, Option B aur Correct zaroori hain.",
    "3. Type: MCQ, Short ya Long. Khali chhorein to options hone par MCQ, warna Short maana jata hai.",
    "4. Correct: A, B, C ya D (1-4 bhi chalta hai). Sirf MCQ ke liye.",
    "5. Marks: poora number 1 ya zyada. Khali ho to MCQ=1, Short=2, Long=5.",
    "6. Difficulty: Easy, Medium ya Hard. Khali ho to Medium.",
    "7. Subject: app mein pehle se maujood subject ka naam. Khali ho to import ke waqt chuna hua subject lagta hai.",
    "8. Ek file mein 2000 sawal tak. Pehle 'Sirf jaanch' chala kar ghaltiyan dekh lein, phir import karein.",
]

SAMPLE_ROWS = [
    ["Biology", "MCQ", "Plant ke kis hissay mein photosynthesis hoti hai?", "Jar", "Patta", "Tana", "Phool", "B", "",
     1, "Easy"],
    ["Biology", "Short", "Photosynthesis kya hai? Mukhtasar likhein.", "", "", "", "", "",
     "Paudhon ka sooraj ki roshni se khana banana.", 2, "Medium"],
    ["Biology", "Long", "Photosynthesis ka amal tafseel se likhein.", "", "", "", "", "",
     "Roshni, pani, CO2, chlorophyll, glucose aur oxygen ka zikar.", 5, "Hard"],
]


def build_template(fmt):
    return build_xlsx(SAMPLE_ROWS, with_help=True) if fmt == "xlsx" else build_csv(SAMPLE_ROWS)
