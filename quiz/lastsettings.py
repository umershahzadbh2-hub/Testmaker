"""Pichli settings yaad rakhna: nayi table nahi, user ki akhri jobs ke params se hi.

Sirf kamyab ya chalti hui jobs ginti mein aati hain (failed/cancelled nahi). Sirf apni jobs (admin ho tab bhi).
Kitab ka hissa (scope, chapters, pages) yaad nahi rakha jata: wo har kitab ke hisaab se alag hota hai.
"""
from . import quick
from .models import GenerationJob

TYPES = (("MCQ", "n_mcq", "marks_mcq"), ("SHORT", "n_short", "marks_short"), ("LONG", "n_long", "marks_long"))
LANGUAGES = {"same", "urdu", "english"}
DIFFICULTIES = {"mixed", "easy", "medium", "hard"}
LOOKBACK = 10


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _recent_params(user):
    """Akhri jobs ke (theek shakl wale) params, sab se nayi pehle."""
    qs = (GenerationJob.objects.filter(owner=user)
          .exclude(status__in=[GenerationJob.FAILED, GenerationJob.CANCELLED])
          .order_by("-created", "-id"))
    for job in qs[:LOOKBACK]:
        p = job.params or {}
        if isinstance(p.get("counts"), dict) and isinstance(p.get("marks"), dict):
            yield p


def generate_defaults(user):
    """GenerateForm ke initial ke liye: tadad, number, zaban, mushkil. Kuch na mile to {}.
    Jis qisam ke number 0/ghalat hon uske number shamil nahi (form ka default rahega)."""
    for p in _recent_params(user):
        out = {}
        for key, n_f, m_f in TYPES:
            n, m = _int(p["counts"].get(key)), _int(p["marks"].get(key))
            if n is not None and n >= 0:
                out[n_f] = n
            if m is not None and m >= 1:
                out[m_f] = m
        if not any(out.get(n_f) for _k, n_f, _m in TYPES):     # sab 0: kaam ka nahi
            continue
        if p.get("language") in LANGUAGES:
            out["language"] = p["language"]
        if p.get("difficulty") in DIFFICULTIES:
            out["difficulty"] = p["difficulty"]
        return out
    return {}


def quick_defaults(user):
    """QuickPaperForm ke liye: kul marks (akhri Quick Paper ke, warna akhri job ke), zaban, mushkil."""
    out, any_marks, quick_marks = {}, None, None
    for p in _recent_params(user):
        if "language" not in out and p.get("language") in LANGUAGES:
            out["language"] = p["language"]
        if "difficulty" not in out and p.get("difficulty") in DIFFICULTIES:
            out["difficulty"] = p["difficulty"]
        t = _int(p.get("total_marks"))
        if t is not None and quick.MIN_MARKS <= t <= quick.MAX_MARKS:
            if any_marks is None:
                any_marks = t
            if quick_marks is None and p.get("quick"):
                quick_marks = t
    marks = quick_marks if quick_marks is not None else any_marks
    if marks is not None:
        out["total_marks"] = marks
    return out
