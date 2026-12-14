"""Quick Paper: teacher sirf kitab aur kul marks batata hai, baaqi tadad khud tay hoti hai."""

MARKS_PER = {"MCQ": 1, "SHORT": 3, "LONG": 5}
MIN_MARKS, MAX_MARKS = 5, 200
PRESETS = (20, 30, 50, 75, 100)


def split_marks(total):
    """Kul marks ko MCQ(1), Short(3), Long(5) mein baantein: taqreeban 30% / 30% / 40%.
    Jod hamesha `total` ke barabar hota hai. Return ({"MCQ": n, ...}, {"MCQ": 1, ...})."""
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
            owner=user, subject=job.book.subject, source_job=job,
            title=title_for(job.book.title, total), duration_minutes=duration_for(total))
        paper.questions.set(approved)
        paper.save_order()
    return paper, True
