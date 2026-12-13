"""Question bank import/export ka Django wala hissa: filter, database mein save, jawab.
File parhna/banana quiz/qbank_io.py mein hai (Django ke baghair)."""
import re
from datetime import date

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse

from . import access, qbank_io, services
from .forms import QuestionForm
from .models import Question

MAX_EXPORT_ROWS = 10000
MAX_ERRORS_SHOWN = 100          # report mein itni ghaltiyan dikhti hain (baqi ginti mein)
FUZZY_CANDIDATE_RATIO = 0.2     # duplicate ka fuzzy muqabla sirf milti-julti lambai wale sawalon se
FORMATS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def max_import_bytes():
    return int(float(getattr(settings, "MAX_IMPORT_MB", 5)) * 1024 * 1024)


def file_response(data, fmt, stem):
    resp = HttpResponse(data, content_type=FORMATS[fmt])
    resp["Content-Disposition"] = f'attachment; filename="{stem}.{fmt}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    return resp


def pick_format(raw):
    fmt = (raw or "xlsx").strip().lower()
    if fmt not in FORMATS:
        raise ValueError("Format xlsx ya csv chunein.")
    return fmt


# ------------------------------------------------------------------ export
def filtered(user, params):
    """School ka question bank, filters ke saath. params: subject, type, level, approved, mine, q.
    Galat filter par ValueError(message)."""
    qs = access.questions_for(user).select_related("subject")
    sid = str(params.get("subject") or "").strip()
    if sid:
        if not sid.isdigit():
            raise ValueError("Subject galat hai.")
        qs = qs.filter(subject_id=int(sid))
    qtype = str(params.get("type") or "").strip().upper()
    if qtype:
        if qtype not in ("MCQ", "SHORT", "LONG"):
            raise ValueError("Sawal ki qisam galat hai.")
        qs = qs.filter(qtype=qtype)
    level = str(params.get("level") or "").strip().upper()
    if level:
        if level not in ("E", "M", "H"):
            raise ValueError("Mushkil Easy/Medium/Hard mein se chunein.")
        qs = qs.filter(difficulty=level)
    appr = str(params.get("approved") or "").strip()
    if appr:
        if appr not in ("0", "1"):
            raise ValueError("Approved ki qeemat galat hai.")
        qs = qs.filter(approved=appr == "1")
    if str(params.get("mine") or "") == "1":
        qs = qs.filter(owner=user)
    term = str(params.get("q") or "").strip()[:100]
    if term:
        qs = qs.filter(text__icontains=term)
    return qs


def export_response(user, params, fmt):
    qs = filtered(user, params).order_by("subject__name", "qtype", "id")[:MAX_EXPORT_ROWS]
    rows = [qbank_io.question_row(q, q.subject.name) for q in qs]
    data = qbank_io.build_xlsx(rows) if fmt == "xlsx" else qbank_io.build_csv(rows)
    return file_response(data, fmt, f"question_bank_{date.today():%Y%m%d}")


def template_response(fmt):
    return file_response(qbank_io.build_template(fmt), fmt, "question_bank_sample")


# ------------------------------------------------------------------ import
def _form_error(form):
    for errs in form.errors.as_data().values():
        for e in errs:
            return e.messages[0]
    return "Maloomat theek nahi."


def _existing_texts(user, subject_id, cache):
    if subject_id not in cache:
        texts = access.questions_for(user).filter(subject_id=subject_id).values_list("text", flat=True)[:5000]
        cache[subject_id] = [services._norm_text(t) for t in texts]
    return cache[subject_id]


def _is_dup(text, seen):
    n = services._norm_text(text)
    if n in set(seen):
        return True
    near = [s for s in seen if abs(len(s) - len(n)) <= FUZZY_CANDIDATE_RATIO * max(len(s), len(n), 1)]
    return services.is_duplicate(text, near) if near else False


def run_import(user, filename, data, default_subject=None, approved=True, skip_duplicates=True, dry_run=False):
    """File ke sawal jaanch kar (dry_run=False ho to) bank mein daalo. qbank_io.ImportFileError poori file kharab ho to.
    Jawab: {total, valid, imported, duplicates, errors: [{row, message}], errors_total, dry_run}"""
    table = qbank_io.read_table(filename, data, max_bytes=max_import_bytes())
    subjects = {s.name.strip().lower(): s for s in access.subjects_for(user)}
    seen_by_subject = {}
    errors, dups, objs = [], 0, []
    for rownum, rec in table:
        clean, errs = qbank_io.normalize_row(rec)
        if errs:
            errors.append({"row": rownum, "message": " ".join(errs)})
            continue
        if clean["subject"]:
            subj = subjects.get(clean["subject"].lower())
            if subj is None:
                errors.append({"row": rownum, "message": f"Subject '{clean['subject']}' app mein nahi hai. Pehle usay banayein."})
                continue
        elif default_subject is not None:
            subj = default_subject
        else:
            errors.append({"row": rownum, "message": "Subject nahi diya (file mein likhein ya import ke waqt chunein)."})
            continue
        form = QuestionForm({**{k: v for k, v in clean.items() if k != "subject"}, "subject": subj.pk}, user=user)
        if not form.is_valid():
            errors.append({"row": rownum, "message": _form_error(form)})
            continue
        seen = _existing_texts(user, subj.pk, seen_by_subject)
        if _is_dup(clean["text"], seen):
            dups += 1
            if skip_duplicates:
                continue
        seen.append(services._norm_text(clean["text"]))
        obj = form.save(commit=False)
        obj.owner = user
        obj.approved = bool(approved)
        objs.append(obj)
    imported = 0
    if objs and not dry_run:
        with transaction.atomic():
            Question.objects.bulk_create(objs, batch_size=300)
        imported = len(objs)
    return {"total": len(table), "valid": len(objs), "imported": imported, "duplicates": dups,
            "skipped_duplicates": dups if skip_duplicates else 0,
            "errors": errors[:MAX_ERRORS_SHOWN], "errors_total": len(errors), "dry_run": bool(dry_run)}
