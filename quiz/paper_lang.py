"""Paper ki zaban: English / Urdu (RTL) / dono (bilingual) ke labels. Django ka koi import nahi (alag se test hoti hai).

Zaban: "en", "ur", "bi". Print page ?lang= se leta hai; na ho to sawalon se pata lagata hai (zyada tar Urdu to "ur").
Sawal ka apna text jaisa likha ho waisa hi chhapta hai; yahan sirf headings, hidayat aur labels badalte hain.
"""
import re

LANGS = ("en", "ur", "bi")
ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")

EN = {
    "subject": "Subject", "class": "Class", "date": "Date", "time": "Time", "min": "min", "total_marks": "Total marks",
    "teacher": "Teacher", "name": "Name", "roll": "Roll No", "section": "Section", "questions": "Questions",
    "max_marks": "Max marks", "obtained": "Marks obtained", "total": "Total", "instructions": "Instructions",
    "answer": "Answer", "key": "ANSWER KEY", "end": "END OF PAPER", "invigilator": "Invigilator",
    "checked": "Checked by", "parent": "Parent / Guardian", "print": "Print / Save as PDF", "q": "Q.",
    "total_rule": "(Total: {t} marks)", "rule": "({n} x {m} = {t})",
    "title": {"MCQ": "MCQs", "SHORT": "Short Questions", "LONG": "Long Questions"},
    "instr": {"MCQ": "Choose the correct option.", "SHORT": "Write short answers of the following questions.",
              "LONG": "Answer the following questions in detail."},
    "letters": {"A": "A", "B": "B", "C": "C"},
}
UR = {
    "subject": "مضمون", "class": "جماعت", "date": "تاریخ", "time": "وقت", "min": "منٹ", "total_marks": "کل نمبر",
    "teacher": "استاد", "name": "نام", "roll": "رول نمبر", "section": "حصہ", "questions": "سوالات",
    "max_marks": "کل نمبر", "obtained": "حاصل کردہ نمبر", "total": "میزان", "instructions": "ہدایات",
    "answer": "جواب", "key": "جوابی کنجی", "end": "پرچہ ختم شد", "invigilator": "نگران",
    "checked": "جانچ کنندہ", "parent": "والد / سرپرست", "print": "پرنٹ / PDF محفوظ کریں", "q": "سوال نمبر ",
    "total_rule": "(کل نمبر: {t})", "rule": "({n} × {m} = {t})",
    "title": {"MCQ": "کثیر الانتخابی سوالات", "SHORT": "مختصر سوالات", "LONG": "تفصیلی سوالات"},
    "instr": {"MCQ": "درست جواب کا انتخاب کریں۔", "SHORT": "درج ذیل سوالات کے مختصر جوابات لکھیں۔",
              "LONG": "درج ذیل سوالات کے تفصیلی جوابات لکھیں۔"},
    "letters": {"A": "الف", "B": "ب", "C": "ج"},
}


def normalize(lang):
    lang = str(lang or "").strip().lower()
    return lang if lang in LANGS else ""


def detect(texts):
    """sawalon ke text ki list -> 'ur' agar aadhe se zyada Urdu/Arabi huroof wale hon, warna 'en'."""
    texts = [t for t in texts if t and t.strip()]
    if not texts:
        return "en"
    urdu = sum(1 for t in texts if len(ARABIC.findall(t)) > len(re.findall(r"[A-Za-z]", t)))
    return "ur" if urdu * 2 > len(texts) else "en"


def _both(en, ur):
    return f"{en} / {ur}"


def labels(lang):
    """Template ke liye labels. 'bi' mein har lafz 'English / اردو'. Dhyan: dict ke andar dict (title, instr, letters) bhi."""
    lang = normalize(lang) or "en"
    if lang == "en":
        return {**EN, "lang": "en", "dir": "ltr"}
    if lang == "ur":
        return {**UR, "lang": "ur", "dir": "rtl"}
    out = {"lang": "bi", "dir": "ltr"}
    for k, v in EN.items():
        if isinstance(v, dict):
            out[k] = {kk: _both(vv, UR[k][kk]) if k in ("title", "instr") else vv for kk, vv in v.items()}
        elif k in ("total_rule", "rule"):
            out[k] = v                       # in mein number hote hain; English hi rehta hai
        elif k == "q":
            out[k] = v
        else:
            out[k] = _both(v, UR[k])
    return out


def apply(sections, lang):
    """layout.build_sections ke nateeje par zaban ke labels (title, instruction, rule, letter); wahi list badalti hai."""
    lang = normalize(lang) or "en"
    if lang == "en":
        return sections
    L = labels(lang)
    for sec in sections:
        code = sec["code"]
        custom = sec["title"] != EN["title"][code]          # template ne apna naam diya ho to wahi rahe
        if not custom:
            sec["title"] = L["title"][code]
        sec["letter"] = L["letters"][sec["letter"]] if lang == "ur" else sec["letter"]
        instr = L["instr"][code]
        sec["instruction"] = f"{L['q']}{sec['qno']} {instr}" if lang == "ur" else f"Q.{sec['qno']} {instr}"
        first = sec["items"][0]["marks"] if sec["items"] else "0"
        sec["rule"] = (L["total_rule"].format(t=sec["marks_str"]) if sec["mixed"]
                       else L["rule"].format(n=sec["count"], m=first, t=sec["marks_str"]))
    return sections
