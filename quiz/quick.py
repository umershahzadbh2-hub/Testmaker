"""Quick Paper: teacher sirf kitab aur kul marks batata hai, baaqi tadad khud tay hoti hai."""

MARKS_PER = {"MCQ": 1, "SHORT": 3, "LONG": 5}
MIN_MARKS, MAX_MARKS = 5, 200
PRESETS = (20, 30, 50, 75, 100)


def split_marks(total, types=None):
    """Kul marks ko MCQ(1), Short(3), Long(5) mein baantein: taqreeban 30% / 30% / 40%.
    Jod hamesha `total` ke barabar hota hai. Return ({"MCQ": n, ...}, {"MCQ": 1, ...})."""
    chosen = [t for t in ("MCQ", "SHORT", "LONG") if types is None or t in types]
    if len(chosen) < 3:
        return _split_some(total, chosen), dict(MARKS_PER)
    mcq = round(total * 0.3)
    short = round(total * 0.3 / 3)
    long = round(total * 0.4 / 5)
    mcq += total - (mcq + short * 3 + long * 5)      # farq MCQ se poora (1 number wale)
    while mcq < 0:                                  # chhote total par MCQ manfi ho sakta hai
        if long:
            long -= 1; mcq += 5
        elif short:
            short -= 1; mcq += 3
        else:
            break
    return {"MCQ": mcq, "SHORT": short, "LONG": long}, dict(MARKS_PER)


def _split_some(total, chosen):
    """Sirf chuni hui qismein (1 ya 2). Jod `total` ke barabar na ban sake to ValueError."""
    weight = {"MCQ": 3, "SHORT": 3, "LONG": 4}
    first, last = chosen[0], chosen[-1]
    ideal = total * weight[first] / (weight[first] + weight[last])
    fits = []
    for a in range(total // MARKS_PER[first] + 1):
        rest = total - a * MARKS_PER[first]
        if first == last:
            if rest == 0:
                fits.append((0, {first: a}))
        elif rest % MARKS_PER[last] == 0:
            fits.append((abs(a * MARKS_PER[first] - ideal), {first: a, last: rest // MARKS_PER[last]}))
    if not fits:
        raise ValueError(total)
    best = min(fits, key=lambda x: x[0])[1]
    return {t: best.get(t, 0) for t in ("MCQ", "SHORT", "LONG")}


def duration_for(total):
    """Kul marks ke hisaab se waqt (minute): 5 ke hisaab se, kam az kam 20, zyada se zyada 180."""
    return min(180, max(20, int(round(total * 1.2 / 5)) * 5))


def title_for(book_title, total):
    return f"{book_title} - {total} marks Test"


def finish(job, user):
    """Review ke baad: baqi sawal manzoor karke paper banao (web aur app dono yahin se).

    Return (paper, created). Is user ka paper pehle se ho to wahi milta hai, naya nahi banta.
    Sawal na hon to (None, False).
    """
    from django.db import transaction

    from .models import GenerationJob, Paper

    with transaction.atomic():
        GenerationJob.objects.select_for_update().get(pk=job.pk)      # double tap se do paper na banen
        existing = job.papers.filter(owner=user).first()
        if existing:
            return existing, False
        if not job.questions.exists():
            return None, False
        job.questions.filter(approved=False).update(approved=True)
        approved = list(job.questions.filter(approved=True).select_related("chapter"))
        total = int((job.params or {}).get("total_marks") or 0) or sum(q.marks for q in approved)
        paper = Paper.objects.create(
            owner=user, subject=job.book.subject_for(user), source_job=job,
            title=title_for(job.book.title, total), duration_minutes=duration_for(total))
        paper.questions.set(approved)
        paper.save_order()
    return paper, True
