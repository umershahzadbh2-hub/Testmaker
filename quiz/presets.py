"""Tadad ke tayyar set ("Monthly Test", "Mid Term", "Final Exam"): ek dabane par Sawal banao form bhar jata hai.

Web (book_detail.html) aur Teacher App (API dashboard ka 'presets') dono yahin se lete hain, is liye
tadad badalni ho to sirf yahan badlein. School ke apne presets (SchoolPreset model) in ke baad aate hain.
"""
from .lastsettings import TYPES

PRESETS = (
    {"key": "monthly", "name": "Monthly Test",
     "counts": {"MCQ": 10, "SHORT": 5, "LONG": 1}, "marks": {"MCQ": 1, "SHORT": 2, "LONG": 5}},      # 25 marks
    {"key": "midterm", "name": "Mid Term",
     "counts": {"MCQ": 20, "SHORT": 6, "LONG": 2}, "marks": {"MCQ": 1, "SHORT": 3, "LONG": 6}},      # 50 marks
    {"key": "final", "name": "Final Exam",
     "counts": {"MCQ": 20, "SHORT": 10, "LONG": 5}, "marks": {"MCQ": 1, "SHORT": 3, "LONG": 5}},     # 75 marks
)


def _entry(key, name, counts, marks):
    d = {"key": key, "name": name}
    for qtype, n_f, m_f in TYPES:
        d[n_f], d[m_f] = counts[qtype], marks[qtype]
    d["total_questions"] = sum(counts.values())
    d["total_marks"] = sum(counts[k] * marks[k] for k in counts)
    return d


def all_presets(school=None):
    """[{key, name, n_mcq, marks_mcq, n_short, marks_short, n_long, marks_long, total_questions, total_marks}]

    Pehle teen tayyar presets; school diya ho to us ke apne presets bhi.
    """
    out = [_entry(p["key"], p["name"], p["counts"], p["marks"]) for p in PRESETS]
    if school is not None:
        for p in school.presets.all():
            out.append(dict(_entry(f"school-{p.pk}", p.name,
                                   {k: getattr(p, n) for k, n, _ in TYPES},
                                   {k: getattr(p, m) for k, _, m in TYPES}), id=p.pk))
    return out
