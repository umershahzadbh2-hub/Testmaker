import logging, mimetypes, random, re
from itertools import groupby
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.utils.html import format_html
from django.db.models import Count, Sum, Case, When, IntegerField, F
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse, JsonResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from django.conf import settings
from . import paper_templates
from .forms import PaperTemplateForm, SubjectForm, QuestionForm, PaperForm, BookForm, ProfileForm, GenerateForm, ReviewEditForm, PaperBuildForm, PaperEditForm
from .models import Question, Paper, Attempt, Answer, Profile, Chapter, GenerationJob
from .forms import TeacherForm, QuickPaperForm, SchoolPresetForm
from . import access, aiusage, billing, dashboard as ops, helpfaq, onboarding, presets, qbank, qbank_io, quick, services

log = logging.getLogger(__name__)

LIST_PER_PAGE = 20      # lambi lists (questions, papers, books) page par itne


def signup(request):
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("dashboard")
    return render(request, "registration/signup.html", {"form": form})


@login_required
def dashboard(request):
    u = request.user
    qs = access.questions_for(u)
    ctx = {
        "n_books": access.books_for(u).count(),
        "n_chapters": access.chapters_for(u).count(),
        "n_q": qs.count(),
        "n_approved": qs.filter(approved=True).count(),
        "n_pending": qs.filter(approved=False).count(),
        "n_p": access.papers_for(u).count(),
        "recent": access.papers_for(u).select_related("subject")[:5],
        "wizard": onboarding.summary(u),
    }
    if settings.ONLINE_TESTS_ENABLED:
        ctx["n_a"] = Attempt.objects.filter(paper__in=access.papers_for(u), finished=True).count()
    return render(request, "quiz/dashboard.html", ctx)


# ---------- profile ----------
@login_required
def profile_edit(request):
    school = access.school_of(request.user)
    admin = access.is_school_admin(request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=school,
                       user=request.user, can_edit_school=admin)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile save ho gayi.")
        return redirect("profile")
    return render(request, "quiz/profile.html", {"form": form, "prof": school, "can_edit_school": admin})


# ---------- school teachers (sirf school admin) ----------
@login_required
@access.admin_required
def teachers(request):
    school = access.school_of(request.user)
    form = TeacherForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        limit_msg = billing.check_add_teacher(school)
        if limit_msg:
            messages.error(request, limit_msg)
            return redirect("teachers")
        with transaction.atomic():
            user = get_user_model().objects.create_user(
                form.cleaned_data["username"], password=form.cleaned_data["password"],
                first_name=form.cleaned_data["first_name"])
            Profile.objects.update_or_create(user=user, defaults={"school": school, "role": Profile.TEACHER,
                                                                "must_change_password": True})
        messages.success(request, f"Teacher \"{user.username}\" ka account ban gaya. Username aur aarzi password unhein de dein.")
        return redirect("teachers")
    members = Profile.objects.filter(school=school).select_related("user").order_by("role", "user__username")
    return render(request, "quiz/teachers.html", {"form": form, "members": members})


@login_required
@access.admin_required
@require_POST
def teacher_toggle(request, pk):
    """Teacher ko deactivate (login band) ya dobara activate karo. Admin khud ko nahi."""
    prof = get_object_or_404(Profile, user_id=pk, school=access.school_of(request.user), role=Profile.TEACHER)
    prof.user.is_active = not prof.user.is_active
    prof.user.save(update_fields=["is_active"])
    messages.success(request, f"{prof.user.username} ka account {'active' if prof.user.is_active else 'band (deactivate)'} ho gaya.")
    return redirect("teachers")


# ---------- subjects ----------
@login_required
def subjects(request):
    form = SubjectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        s = form.save(commit=False); s.owner = request.user; s.save()
        return redirect("subjects")
    items = access.subjects_for(request.user).annotate(n=Count("question"))
    return render(request, "quiz/subjects.html", {"form": form, "items": items})


@login_required
@access.admin_required
@require_POST
def subject_delete(request, pk):
    get_object_or_404(access.subjects_for(request.user), pk=pk).delete()
    return redirect("subjects")


# ---------- questions ----------
@login_required
def question_list(request):
    qs = access.questions_for(request.user).select_related("subject")
    sid, qtype, term = request.GET.get("subject"), request.GET.get("type"), request.GET.get("q")
    if sid: qs = qs.filter(subject_id=sid)
    if qtype: qs = qs.filter(qtype=qtype)
    if term: qs = qs.filter(text__icontains=term)
    page = Paginator(qs, LIST_PER_PAGE).get_page(request.GET.get("page"))
    keep = request.GET.copy(); keep.pop("page", None)
    return render(request, "quiz/question_list.html", {
        "items": page.object_list, "page": page, "keep": keep.urlencode(), "subjects": access.subjects_for(request.user),
        "sid": sid or "", "qtype": qtype or "", "term": term or ""})


@login_required
def question_export(request):
    try:
        fmt = qbank.pick_format(request.GET.get("format"))
        return qbank.export_response(request.user, request.GET, fmt)
    except ValueError as e:
        messages.error(request, str(e))
        return redirect("question_list")


@login_required
def question_import_template(request):
    try:
        return qbank.template_response(qbank.pick_format(request.GET.get("format")))
    except ValueError as e:
        messages.error(request, str(e))
        return redirect("question_import")


@login_required
def question_import(request):
    subjects = access.subjects_for(request.user)
    ctx = {"subjects": subjects, "report": None, "max_mb": settings.MAX_IMPORT_MB, "sid": "",
           "approved": True, "skip_dups": True}
    if request.method == "POST":
        f = request.FILES.get("file")
        sid = (request.POST.get("subject") or "").strip()
        ctx.update(sid=sid, approved="approved" in request.POST, skip_dups="skip_duplicates" in request.POST)
        subject = subjects.filter(pk=int(sid)).first() if sid.isdigit() else None
        if f is None:
            messages.error(request, "Pehle .xlsx ya .csv file chunein.")
        elif sid and subject is None:
            messages.error(request, "Subject sahi nahi.")
        else:
            try:
                ctx["report"] = qbank.run_import(
                    request.user, f.name, f.read(qbank.max_import_bytes() + 1), default_subject=subject,
                    approved=ctx["approved"], skip_duplicates=ctx["skip_dups"],
                    dry_run=request.POST.get("action") != "import")
            except qbank_io.ImportFileError as e:
                messages.error(request, str(e))
            else:
                r = ctx["report"]
                if not r["dry_run"]:
                    messages.success(request, f"{r['imported']} sawal import ho gaye.")
    return render(request, "quiz/question_import.html", ctx)


@login_required
def question_edit(request, pk=None):
    obj = get_object_or_404(access.editable_questions(request.user), pk=pk) if pk else None
    if not access.subjects_for(request.user).exists():
        messages.info(request, "Pehle ek subject banayein.")
        return redirect("subjects")
    form = QuestionForm(request.POST or None, instance=obj, user=request.user)
    if request.method == "POST" and form.is_valid():
        q = form.save(commit=False)
        if not q.pk:
            q.owner = request.user
        q.save()
        messages.success(request, "Sawal save ho gaya.")
        return redirect("question_add" if "save_add" in request.POST else "question_list")
    return render(request, "quiz/question_form.html", {"form": form, "obj": obj})


@login_required
@require_POST
def question_approve(request, pk):
    q = get_object_or_404(access.editable_questions(request.user), pk=pk)
    q.approved = True
    q.save(update_fields=["approved"])
    return redirect(_safe_next(request, "question_list"))


@login_required
@require_POST
def question_delete(request, pk):
    get_object_or_404(access.editable_questions(request.user), pk=pk).delete()
    return redirect(_safe_next(request, "question_list"))


# ---------- papers ----------
@login_required
def paper_list(request):
    items = access.papers_for(request.user).select_related("subject").annotate(n=Count("questions")).order_by("-created", "-id")
    page = Paginator(items, LIST_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "quiz/paper_list.html", {"items": page.object_list, "page": page, "keep": ""})


@login_required
def paper_create(request):
    form = PaperForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        paper = form.save(commit=False); paper.owner = request.user; paper.save()
        chosen = list(form.cleaned_data["questions"])
        n = form.cleaned_data.get("random_count")
        if not chosen and n:
            pool = list(access.questions_for(request.user).filter(subject=paper.subject, approved=True))
            chosen = random.sample(pool, min(n, len(pool)))
        paper.questions.set(chosen)
        paper.save_order()
        if not chosen:
            messages.warning(request, "Paper mein abhi koi sawal nahi hai.")
        return redirect("paper_detail", pk=paper.pk)
    return render(request, "quiz/paper_form.html", {"form": form})


@login_required
def paper_detail(request, pk):
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    link = request.build_absolute_uri(f"/t/{paper.code}/")
    return render(request, "quiz/paper_detail.html", {
        "paper": paper, "link": link, "questions": paper.ordered_questions(),
        "attempts": paper.attempts.filter(finished=True)})


def _paper_layout(paper):
    from .layout import build_sections, totals
    paper.tpl = tpl = paper_templates.resolve(paper, access.school_of(paper.owner))
    titles = {"MCQ": tpl["mcq_title"], "SHORT": tpl["short_title"], "LONG": tpl["long_title"]}
    sections = build_sections(paper.ordered_questions(), settings.SHORT_LINES_PER_MARK, settings.LONG_LINES_PER_MARK,
                              titles)
    return sections, totals(sections)


@login_required
def paper_print(request, pk):
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    sections, tot = _paper_layout(paper)
    prof = access.school_of(request.user)
    return render(request, "quiz/paper_print.html", {
        "prof": prof, "teacher_name": paper.owner.first_name, "paper": paper,
        "sections": sections, "tot": tot, "key": request.GET.get("key") == "1"})


@login_required
def paper_award_list(request, pk):
    """Marks likhne ki sheet: Roll No, Name, section-wise marks, total (khali rows)."""
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    sections, tot = _paper_layout(paper)
    prof = access.school_of(request.user)
    try:
        n = int(request.GET.get("rows", settings.AWARD_LIST_ROWS))
    except ValueError:
        n = settings.AWARD_LIST_ROWS
    n = min(max(n, 1), 100)
    return render(request, "quiz/award_list.html", {
        "prof": prof, "paper": paper, "sections": sections, "tot": tot, "rows": range(1, n + 1), "n": n,
        "teacher_name": paper.owner.first_name})


@login_required
def paper_pdf(request, pk):
    """Paper (ya answer key) ko asli PDF file ki tarah download karao."""
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    try:
        from .pdf import build_paper_pdf
    except ImportError:
        messages.error(request, "PDF ke liye reportlab chahiye: pip install reportlab")
        return redirect("paper_detail", pk=pk)
    key = request.GET.get("key") == "1"
    from .pdf import ARABIC, _urdu_font
    if not _urdu_font() and any(ARABIC.search(" ".join([q.text, q.option_a, q.option_b, q.option_c, q.option_d, q.answer_note]))
                                for q in paper.ordered_questions()):
        # Urdu text ko is PDF mein dibbe (■) ban jate hain; browser ka print page theek likhta hai.
        messages.info(request, "Urdu paper ka PDF yahan se saaf nahi banta. Is page par browser menu mein "
                               "Print / Share > Print > 'Save as PDF' chunein.")
        return redirect(f"{reverse('paper_print', args=[pk])}{'?key=1' if key else ''}")
    sections, tot = _paper_layout(paper)
    prof = access.school_of(request.user)
    data = build_paper_pdf(paper, prof, paper.owner.first_name, sections, tot, key=key)
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", paper.title).strip("_") or f"paper_{paper.pk}"
    resp = HttpResponse(data, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{name}{"_key" if key else ""}.pdf"'
    return resp


@login_required
@require_POST
def paper_delete(request, pk):
    get_object_or_404(access.papers_for(request.user), pk=pk).delete()
    return redirect("paper_list")


# ---------- student side ----------
def _online_or_404():
    """Online test band ho to student URLs 404 dein."""
    if not settings.ONLINE_TESTS_ENABLED:
        raise Http404("Online test band hai.")


def take_start(request, code):
    _online_or_404()
    paper = get_object_or_404(Paper, code=code, is_online=True)
    if request.method == "POST":
        name = request.POST.get("student_name", "").strip()
        if name:
            a = Attempt.objects.create(paper=paper, student_name=name,
                                       roll_no=request.POST.get("roll_no", "").strip())
            return redirect("take_attempt", token=a.token)
    return render(request, "quiz/take_start.html", {"paper": paper})


def take_attempt(request, token):
    _online_or_404()
    a = get_object_or_404(Attempt, token=token)
    if a.finished:
        return redirect("take_result", token=a.token)
    qs = list(a.paper.questions.all())
    if a.paper.shuffle:
        random.Random(str(a.token)).shuffle(qs)  # stable order per student
    if request.method == "POST" or a.seconds_left() <= 0:
        score = total = 0
        for q in qs:
            ch = request.POST.get(f"q{q.id}", "") if request.method == "POST" else ""
            tx = request.POST.get(f"t{q.id}", "") if request.method == "POST" else ""
            ok = False
            if q.qtype == Question.MCQ:
                total += q.marks
                ok = bool(ch) and ch == q.correct
                score += q.marks if ok else 0
            Answer.objects.create(attempt=a, question=q, choice=ch, text=tx, is_correct=ok)
        a.score, a.total, a.finished = score, total, True
        a.save()
        return redirect("take_result", token=a.token)
    return render(request, "quiz/take_attempt.html", {"a": a, "paper": a.paper, "questions": qs})


def take_result(request, token):
    _online_or_404()
    a = get_object_or_404(Attempt, token=token)
    if not a.finished:
        return redirect("take_attempt", token=a.token)
    return render(request, "quiz/take_result.html", {"a": a, "answers": a.answers.select_related("question")})


# ---------- books & AI question generation ----------
@login_required
def book_list(request):
    if not access.subjects_for(request.user).exists():
        messages.info(request, "Pehle ek subject banayein.")
        return redirect("subjects")
    admin = access.is_school_admin(request.user)
    if request.method == "POST" and not admin:
        raise PermissionDenied("Book sirf school admin upload kar sakta hai.")
    form = BookForm(request.POST or None, request.FILES or None, user=request.user) if admin else None
    if request.method == "POST" and form.is_valid():
        limit_msg = billing.check_add_book(access.school_of(request.user))
        if limit_msg:
            messages.error(request, limit_msg)
            return redirect("book_list")
        b = form.save(commit=False); b.owner = request.user
        b.page_count = form.page_count
        b.save()
        messages.success(request, f"Kitab upload ho gayi ({b.page_count} pages).")
        return redirect("book_detail", pk=b.pk)
    items = access.books_for(request.user).annotate(nq=Count("questions")).order_by("-uploaded", "-id")
    page = Paginator(items, LIST_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "quiz/book_list.html", {"form": form, "items": page.object_list, "page": page, "keep": ""})


def _jobs_today(user):
    start = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    return GenerationJob.objects.filter(owner=user, created__gte=start).count()


def _jobs_left(user):
    """Aaj kitne generation jobs aur ban sakte hain (None = koi had nahi)."""
    cap = billing.jobs_per_day(access.school_of(user))
    return None if cap <= 0 else max(0, cap - _jobs_today(user))


def _book_ctx(book, form, user=None):
    chapters = list(book.chapters.all())
    return {
        "jobs_left": _jobs_left(user) if user else None,
        "max_jobs": billing.jobs_per_day(access.school_of(user)) if user else settings.MAX_JOBS_PER_DAY,
        "book": book, "form": form, "chapters": chapters, "MAX_Q": settings.MAX_QUESTIONS_PER_JOB,
        "chapter_data": [{"id": c.pk, "start": c.start_page, "end": c.end_page} for c in chapters],
        "selected_ids": {str(i) for i in (form.data.getlist("chapters") if form.is_bound else [])},
        "n_chapters": len(chapters),
        "presets": presets.all_presets(access.school_of(user) if user else None),
        "jobs": book.jobs.all()[:5],
        "pending": (access.editable_questions(user).filter(book=book) if user else book.questions.all()).filter(approved=False).count(),
        "total": (access.questions_for(user).filter(book=book) if user else book.questions.all()).filter(approved=True).count()}


@login_required
def book_detail(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    return render(request, "quiz/book_detail.html", _book_ctx(book, GenerateForm(book=book, user=request.user), request.user))


@login_required
def quick_paper(request):
    """Quick Paper: kitab aur kul marks chunein, AI sawal banata hai. Review ek dafa, phir ek click mein paper."""
    user = request.user
    if not access.books_for(user).exists():
        messages.info(request, "Pehle ek kitab upload honi chahiye (school admin upload karta hai).")
        return redirect("book_list")
    form = QuickPaperForm(request.POST or None, user=user)
    if request.method == "GET" and request.GET.get("book", "").isdigit():
        form.initial["book"] = int(request.GET["book"])
    if request.method == "POST":
        if _jobs_left(user) == 0:
            messages.error(request, f"Aaj ki had poori ho gayi: ek din mein {billing.jobs_per_day(access.school_of(user))} sawal banane ki requests ho sakti hain. Kal dobara koshish karein.")
        elif form.is_valid():
            key_msg = services.key_problem(access.school_of(user), user)
            quota_msg = None if key_msg else billing.check_generate(access.school_of(user), form.params.get("total_questions", 0))
            if key_msg:
                messages.error(request, key_msg)
            elif quota_msg:
                messages.error(request, format_html('{} <a href="{}">Plan dekhein</a>', quota_msg, reverse("plan")))
            else:
                job = GenerationJob.objects.create(owner=user, book=form.cleaned_data["book"], params=form.params,
                                                   status=GenerationJob.QUEUED)
                services.start_job(job.pk)
                return redirect("job_detail", pk=job.pk)
    return render(request, "quiz/quick_paper.html", {
        "form": form, "presets": quick.PRESETS, "min_marks": quick.MIN_MARKS, "max_marks": quick.MAX_MARKS,
        "jobs_left": _jobs_left(user)})


@login_required
@require_POST
def quick_finish(request, job_pk):
    """Quick job ka review ho chuka: baqi pending sawal approve karo aur default settings se paper bana do."""
    job = get_object_or_404(access.jobs_for(request.user), pk=job_pk)
    if not (job.params or {}).get("quick"):
        raise Http404("Yeh Quick Paper ki request nahi hai.")
    paper, created = quick.finish(job, request.user)
    if paper is None:
        messages.warning(request, "Abhi koi sawal nahi bana. Pehle sawal banne dein ya dobara koshish karein.")
        return redirect("job_detail", pk=job.pk)
    if not created:
        messages.info(request, "Is request ka paper pehle se bana hua hai.")
        return redirect("paper_edit", pk=paper.pk)
    messages.success(request, f"Paper ban gaya ({paper.questions.count()} sawal). Title, class aur date neeche theek kar lein, phir Print dabayein.")
    return redirect("paper_edit", pk=paper.pk)


@login_required
@require_POST
def book_generate(request, pk):
    """Sawal banane ki request save karo (GenerationJob). AI ka kaam Step 4 me judega."""
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    form = GenerateForm(request.POST, book=book)
    if _jobs_left(request.user) == 0:
        messages.error(request, f"Aaj ki had poori ho gayi: ek din mein {billing.jobs_per_day(access.school_of(request.user))} sawal banane ki requests ho sakti hain. Kal dobara koshish karein.")
        return render(request, "quiz/book_detail.html", _book_ctx(book, form, request.user))
    if not form.is_valid():
        return render(request, "quiz/book_detail.html", _book_ctx(book, form, request.user))
    key_msg = services.key_problem(access.school_of(request.user), request.user)
    quota_msg = None if key_msg else billing.check_generate(access.school_of(request.user), form.params.get("total_questions", 0))
    if key_msg or quota_msg:
        messages.error(request, key_msg or format_html('{} <a href="{}">Plan dekhein</a>', quota_msg, reverse("plan")))
        return render(request, "quiz/book_detail.html", _book_ctx(book, form, request.user))
    job = GenerationJob.objects.create(owner=request.user, book=book, params=form.params, status=GenerationJob.QUEUED)
    return redirect("job_detail", pk=job.pk)


@login_required
def job_detail(request, pk):
    job = services.refresh_job_state(get_object_or_404(access.jobs_for(request.user), pk=pk))
    p = job.params or {}
    rows = [(label, p.get("counts", {}).get(k, 0), p.get("marks", {}).get(k, 0),
             p.get("counts", {}).get(k, 0) * p.get("marks", {}).get(k, 0))
            for k, label in (("MCQ", "MCQ"), ("SHORT", "Short sawal"), ("LONG", "Long sawal"))]
    return render(request, "quiz/job_detail.html", {
        "job": job, "p": p, "rows": rows, "n_made": job.questions.count(), "ai": aiusage.job_summary(job),
        "n_pending": job.questions.filter(approved=False).count()})


@login_required
def job_status(request, pk):
    """Progress bar ke liye JSON (page har 3 second mein poochta hai)."""
    job = services.refresh_job_state(get_object_or_404(access.jobs_for(request.user), pk=pk))
    return JsonResponse({
        "status": job.status, "active": job.is_active, "percent": job.percent,
        "done": job.done_steps, "total": job.total_steps, "message": job.message,
        "made": job.questions.count(), "review_url": reverse("job_review", args=[job.pk])})


@login_required
@require_POST
def job_start(request, pk):
    """Start ya Retry. Background thread mein AI ka kaam shuru karta hai."""
    job = get_object_or_404(access.jobs_for(request.user), pk=pk)
    if not services.start_job(job.pk):
        messages.warning(request, "Yeh kaam abhi shuru nahi ho sakta (pehle se chal raha hai ya mukammal hai).")
    return redirect("job_detail", pk=job.pk)


@login_required
@require_POST
def job_cancel(request, pk):
    job = get_object_or_404(access.jobs_for(request.user), pk=pk)
    if job.status == GenerationJob.QUEUED:
        GenerationJob.objects.filter(pk=job.pk, status=GenerationJob.QUEUED).update(
            status=GenerationJob.CANCELLED, finished=timezone.now(), message="Kaam shuru hone se pehle cancel kiya.")
    elif job.status == GenerationJob.RUNNING:
        GenerationJob.objects.filter(pk=job.pk).update(
            cancel_requested=True, message="Radd ho raha hai, ek lamha...")
    return redirect("job_detail", pk=job.pk)


def _safe_next(request, default):
    """next sirf isi site ka rasta ho sakta hai (open redirect se bachao)."""
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()},
                                               require_https=request.is_secure()):
        return nxt
    return default


REVIEW_PER_PAGE = 25
TYPE_RANK = Case(When(qtype="MCQ", then=0), When(qtype="SHORT", then=1), default=2, output_field=IntegerField())


def _review_scope(request, job_pk=None, book_pk=None):
    """(job, book, queryset). Job: uska owner ya school admin. Book: school ki library; sawal sirf apne (admin: sab)."""
    if job_pk:
        job = get_object_or_404(access.jobs_for(request.user), pk=job_pk)
        return job, job.book, Question.objects.filter(generation=job)
    book = get_object_or_404(access.books_for(request.user), pk=book_pk)
    return None, book, access.editable_questions(request.user).filter(book=book)


@login_required
def review(request, job_pk=None, book_pk=None):
    job, book, base = _review_scope(request, job_pk, book_pk)
    status = request.GET.get("status", "pending")
    qtype, chap = request.GET.get("type", ""), request.GET.get("chapter", "")
    qs = base.select_related("chapter")
    if status == "pending":
        qs = qs.filter(approved=False)
    elif status == "approved":
        qs = qs.filter(approved=True)
    if qtype in ("MCQ", "SHORT", "LONG"):
        qs = qs.filter(qtype=qtype)
    if chap == "none":
        qs = qs.filter(chapter__isnull=True)
    elif chap.isdigit():
        qs = qs.filter(chapter_id=int(chap))
    qs = qs.annotate(rank=TYPE_RANK).order_by(F("chapter__order").asc(nulls_last=True), "chapter_id", "rank", "id")
    page = Paginator(qs, REVIEW_PER_PAGE).get_page(request.GET.get("page"))
    groups = []
    for (cid, t), items in groupby(page.object_list, key=lambda q: (q.chapter_id, q.qtype)):
        items = list(items)
        groups.append({"chapter": items[0].chapter, "cid": cid, "qtype": t,
                       "label": items[0].get_qtype_display(), "items": items,
                       "new_chapter": not groups or groups[-1]["cid"] != cid})
    n_pending = base.filter(approved=False).count()
    approved = base.filter(approved=True)
    keep = request.GET.copy(); keep.pop("page", None)
    target = (job.params or {}).get("total_marks") if job else None
    approved_marks = approved.aggregate(m=Sum("marks"))["m"] or 0
    return render(request, "quiz/review.html", {
        "job": job, "book": book, "page": page, "groups": groups,
        "chapters": book.chapters.all(), "status": status, "qtype": qtype, "chap": chap,
        "n_pending": n_pending, "n_approved": approved.count(), "approved_marks": approved_marks,
        "target_marks": target, "keep": keep.urlencode(),
        "bulk_url": reverse("job_review_bulk", args=[job.pk]) if job else reverse("book_review_bulk", args=[book.pk])})


@login_required
@require_POST
def review_bulk(request, job_pk=None, book_pk=None):
    job, book, base = _review_scope(request, job_pk, book_pk)
    action, back = request.POST.get("action"), _safe_next(
        request, reverse("job_review", args=[job.pk]) if job else reverse("book_review", args=[book.pk]))
    pending = base.filter(approved=False)
    if action == "approve_all":
        messages.success(request, f"{pending.update(approved=True)} sawal manzoor ho gaye.")
    elif action == "approve_chapter":
        cid = request.POST.get("chapter", "")
        part = pending.filter(chapter__isnull=True) if cid == "none" else pending.filter(chapter_id=cid) if cid.isdigit() else pending.none()
        messages.success(request, f"{part.update(approved=True)} sawal manzoor ho gaye.")
    elif action == "delete_pending":
        n = pending.count()
        pending.delete()
        messages.success(request, f"{n} review baqi sawal delete ho gaye.")
    return redirect(back)


@login_required
def review_edit(request, pk):
    q = get_object_or_404(access.editable_questions(request.user), pk=pk)
    back = _safe_next(request, reverse("question_list"))
    form = ReviewEditForm(request.POST or None, instance=q)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if "save_approve" in request.POST:
            obj.approved = True
        obj.save()
        messages.success(request, "Sawal save ho gaya." + (" Manzoor bhi ho gaya." if obj.approved and "save_approve" in request.POST else ""))
        return redirect(back)
    return render(request, "quiz/review_edit.html", {"form": form, "q": q, "next": back})


@login_required
@require_POST
def question_regenerate(request, pk):
    q = get_object_or_404(access.editable_questions(request.user), pk=pk)
    try:
        services.regenerate_question(q)
        messages.success(request, "Naya sawal ban gaya (review baqi hai).")
    except services.AIError as e:
        log.warning("Regenerate question %s failed: %s", pk, services._scrub(e))
        messages.error(request, f"Naya sawal nahi ban saka: {services.explain(e, request.user)}")
    except Exception:
        log.exception("Regenerate question %s crashed", pk)
        messages.error(request, "Naya sawal nahi ban saka, dobara koshish karein.")
    return redirect(_safe_next(request, reverse("question_list")))


@login_required
@require_POST
def book_approve_all(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    n = access.editable_questions(request.user).filter(book=book, approved=False).update(approved=True)
    messages.success(request, f"{n} sawal manzoor ho gaye.")
    return redirect("book_detail", pk=pk)


@login_required
def book_file(request, pk):
    """Book ki PDF sirf login kiye hue, usi school ke user ko (public link nahi)."""
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    try:
        fh = book.file.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404("File nahi mili.")
    resp = FileResponse(fh, content_type="application/pdf")
    resp["Content-Disposition"] = 'inline; filename="book.pdf"'
    resp["Cache-Control"] = "private, no-store"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@login_required
def logo_file(request, name):
    """School ka logo sirf usi school ke login kiye hue user ko."""
    school = access.school_of(request.user)
    if not school.logo or school.logo.name != f"logos/{name}":
        raise Http404("Logo nahi mila.")
    try:
        fh = school.logo.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404("Logo nahi mila.")
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if ctype not in ("image/png", "image/jpeg", "image/webp"):
        raise Http404("Logo nahi mila.")
    resp = FileResponse(fh, content_type=ctype)
    resp["Cache-Control"] = "private, max-age=3600"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@login_required
@access.admin_required
@require_POST
def book_delete(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    book.file.delete(save=False)
    book.delete()   # is book ke questions bank me rehte hain
    return redirect("book_list")


# ---------- chapters ----------
def _renumber_chapters(book):
    for i, c in enumerate(book.chapters.order_by("start_page"), 1):
        if c.order != i:
            Chapter.objects.filter(pk=c.pk).update(order=i)


def _read_chapter_post(request, book, exclude_pk=None):
    """POST se (title, start, end) lo; galti ho to (None, None, None, "message")."""
    title = request.POST.get("title", "").strip()
    try:
        start, end = int(request.POST.get("start_page", "")), int(request.POST.get("end_page", ""))
    except ValueError:
        return None, None, None, "Page numbers sahi likhein."
    if not title:
        return None, None, None, "Chapter ka naam likhein."
    if start < 1 or end > book.page_count:
        return None, None, None, f"Pages 1 se {book.page_count} ke darmiyan hone chahiye."
    if start > end:
        return None, None, None, "Shuru ka page, aakhri page se bara nahi ho sakta."
    clash = book.chapter_overlap(start, end, exclude_pk)
    if clash:
        return None, None, None, f"Yeh pages pehle se \"{clash.title}\" (pages {clash.start_page}-{clash.end_page}) me hain."
    return title[:200], start, end, None


@login_required
def book_chapters(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    return render(request, "quiz/book_chapters.html", {"book": book, "chapters": book.chapters.all()})


@login_required
@access.admin_required
@require_POST
def chapter_add(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    title, start, end, err = _read_chapter_post(request, book)
    if err:
        messages.error(request, err)
    else:
        Chapter.objects.create(book=book, title=title, start_page=start, end_page=end)
        _renumber_chapters(book)
        messages.success(request, "Chapter add ho gaya.")
    return redirect("book_chapters", pk=pk)


@login_required
@access.admin_required
@require_POST
def chapter_edit(request, pk, cid):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    ch = get_object_or_404(Chapter, pk=cid, book=book)
    title, start, end, err = _read_chapter_post(request, book, exclude_pk=ch.pk)
    if err:
        messages.error(request, err)
    else:
        ch.title, ch.start_page, ch.end_page = title, start, end
        ch.save()
        _renumber_chapters(book)
        messages.success(request, "Chapter save ho gaya.")
    return redirect("book_chapters", pk=pk)


@login_required
@access.admin_required
@require_POST
def chapter_delete(request, pk, cid):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    get_object_or_404(Chapter, pk=cid, book=book).delete()
    _renumber_chapters(book)
    return redirect("book_chapters", pk=pk)


@login_required
@access.admin_required
@require_POST
def chapters_detect(request, pk):
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    try:
        first = int(request.POST.get("first_page", 1))
    except ValueError:
        first = 1
    first = min(max(first, 1), max(book.page_count, 1))
    found, source = services.detect_chapters(book, first)
    if not found:
        messages.warning(request, "Chapters khud nahi mile. Neeche 'Chapter add karein' se khud likh lein.")
        return redirect("book_chapters", pk=pk)
    with transaction.atomic():
        book.chapters.all().delete()
        Chapter.objects.bulk_create([
            Chapter(book=book, title=c["title"], start_page=c["start"], end_page=c["end"], order=i)
            for i, c in enumerate(found, 1)])
    if source == "outline":
        messages.success(request, f"{len(found)} chapters PDF ke bookmarks se mil gaye. Ek dafa check kar lein.")
    else:
        messages.success(request, f"{len(found)} chapters AI ne fehrist se nikale. Page numbers zaroor check karein "
                                  "(zarurat ho to upar wala 'page 1 ka PDF page' badal kar dobara try karein).")
    return redirect("book_chapters", pk=pk)


# ---------- paper builder / editor ----------
@login_required
def paper_from_job(request, job_pk):
    """Review ke baad: job ke approved sawalon se paper banao."""
    job = get_object_or_404(access.jobs_for(request.user), pk=job_pk)
    approved = list(job.questions.filter(approved=True).select_related("chapter"))
    if not approved:
        messages.warning(request, "Paper ke liye pehle kam az kam ek sawal manzoor karein.")
        return redirect("job_review", job_pk=job.pk)
    form = PaperBuildForm(request.POST or None, user=request.user, initial={"title": f"{job.book.title} - Test", "duration_minutes": 60})
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            paper = form.save(commit=False)
            paper.owner, paper.subject, paper.source_job = request.user, job.book.subject, job
            paper.save()
            paper.questions.set(approved)
            paper.save_order()
        pending = job.questions.filter(approved=False).count()
        messages.success(request, f"Paper ban gaya ({len(approved)} sawal)." +
                         (f" {pending} sawal ka review baqi hai, woh paper mein nahi aaye." if pending else ""))
        return redirect("paper_edit", pk=paper.pk)
    return render(request, "quiz/paper_build.html", {
        "form": form, "job": job, "n": len(approved), "marks": sum(q.marks for q in approved),
        "target": (job.params or {}).get("total_marks"), "pending": job.questions.filter(approved=False).count()})


@login_required
def paper_edit(request, pk):
    paper = get_object_or_404(access.papers_for(request.user).select_related("source_job"), pk=pk)
    form = PaperEditForm(request.POST or None, instance=paper, user=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Paper save ho gaya.")
        return redirect("paper_edit", pk=paper.pk)
    sections = paper.sections()
    total = sum(s["marks"] for s in sections)
    target = paper.target_marks
    return render(request, "quiz/paper_edit.html", {
        "paper": paper, "form": form, "sections": sections, "total": total,
        "n_questions": sum(len(s["items"]) for s in sections),
        "target": target, "differs": target is not None and total != target})


def _paper_q(request, pk, qid):
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    return paper, get_object_or_404(paper.questions, pk=qid)


@login_required
@require_POST
def paper_q_remove(request, pk, qid):
    paper, q = _paper_q(request, pk, qid)
    ids = [x.id for x in paper.ordered_questions() if x.id != q.id]
    paper.questions.remove(q)
    paper.save_order(ids)
    messages.success(request, "Sawal paper se hata diya (sawalon ke bank mein maujood hai).")
    return redirect("paper_edit", pk=pk)


@login_required
@require_POST
def paper_q_move(request, pk, qid, direction):
    paper, q = _paper_q(request, pk, qid)
    if direction not in ("up", "down"):
        raise Http404
    sections = paper.sections()
    for sec in sections:
        ids = [x.id for x in sec["items"]]
        if q.id in ids:
            i, j = ids.index(q.id), ids.index(q.id) + (-1 if direction == "up" else 1)
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                sec["items"] = ids
            break
    paper.save_order([x if isinstance(x, int) else x.id for sec in sections for x in sec["items"]])
    return redirect(f"{reverse('paper_edit', args=[pk])}#q{q.id}")


@login_required
def paper_pick(request, pk, qid=None):
    """Question bank se sawal chunna: qid ho to 'Swap' (wohi qisam), warna 'Add'."""
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    old = get_object_or_404(paper.questions, pk=qid) if qid else None
    cands = access.questions_for(request.user).filter(subject=paper.subject, approved=True) \
        .exclude(pk__in=paper.questions.values("pk")).select_related("chapter", "book")
    qtype = old.qtype if old else request.GET.get("type", "")
    if qtype in ("MCQ", "SHORT", "LONG"):
        cands = cands.filter(qtype=qtype)
    chap, term = request.GET.get("chapter", ""), request.GET.get("q", "").strip()
    if chap == "none":
        cands = cands.filter(chapter__isnull=True)
    elif chap.isdigit():
        cands = cands.filter(chapter_id=int(chap))
    if term:
        cands = cands.filter(text__icontains=term)
    if request.method == "POST":
        new = get_object_or_404(cands, pk=request.POST.get("pick") or 0)
        ids = [x.id for x in paper.ordered_questions()]
        paper.questions.add(new)
        if old:
            paper.questions.remove(old)
            ids = [new.id if i == old.id else i for i in ids]
            paper.save_order(ids)
            messages.success(request, "Sawal badal diya gaya.")
            return redirect("paper_edit", pk=pk)
        paper.save_order(ids + [new.id])
        messages.success(request, "Sawal paper mein shamil ho gaya.")
        return redirect(_safe_next(request, reverse("paper_add", args=[pk])))
    chapters = Chapter.objects.filter(questions__in=access.questions_for(request.user).filter(
        subject=paper.subject, approved=True)).distinct().select_related("book")
    cands = cands.annotate(rank=TYPE_RANK).order_by(F("chapter__order").asc(nulls_last=True), "chapter_id", "rank", "id")
    page = Paginator(cands, 20).get_page(request.GET.get("page"))
    keep = request.GET.copy(); keep.pop("page", None)
    return render(request, "quiz/paper_pick.html", {
        "paper": paper, "old": old, "page": page, "chapters": chapters, "chap": chap, "qtype": qtype,
        "term": term, "keep": keep.urlencode()})


def urdu_font(request):
    """Jameel Noori Nastaleeq (webfonts/ se). Browser ek dafa download kar ke cache kar leta hai."""
    path = settings.BASE_DIR / "webfonts" / "JameelNooriNastaleeq.ttf"
    if not path.is_file():
        raise Http404()
    resp = FileResponse(open(path, "rb"), content_type="font/ttf")
    resp["Cache-Control"] = "public, max-age=2592000"
    return resp


# ---------- subscription plan (Step 29) ----------
@login_required
def plan_page(request):
    """School ka maujooda plan, istemal aur doosre plans (upgrade abhi admin ke zariye; payment Step 30 mein)."""
    school = access.school_of(request.user)
    summary = billing.usage_summary(school)
    plans = list(billing.Plan.objects.filter(is_active=True))
    return render(request, "quiz/plan.html", {
        "summary": summary, "plans": plans, "current_code": summary["plan"]["code"],
        "jobs_left": _jobs_left(request.user),
        "support_phone": settings.TEACHER_SUPPORT_PHONE, "support_email": settings.TEACHER_SUPPORT_EMAIL})


# ---------- AI token aur kharcha (Step 31, sirf school admin) ----------
@login_required
@access.admin_required
def usage_page(request):
    school = access.school_of(request.user)
    this_month = aiusage.month_start()
    return render(request, "quiz/usage.html", {
        "month": aiusage.summary(school, this_month), "total": aiusage.summary(school),
        "users": aiusage.by_user(school, this_month), "months": aiusage.by_month(school, 6),
        "rate": settings.USD_TO_PKR})


# ---------- admin dashboard (Step 32, sirf staff) ----------
@login_required
def ops_dashboard(request):
    """Poore platform ke users, istemal aur revenue. Sirf is_staff/superuser."""
    if not request.user.is_staff:
        raise PermissionDenied("Yeh page sirf admin (staff) ke liye hai.")
    return render(request, "quiz/ops_dashboard.html", {**ops.overview(), "rate": settings.USD_TO_PKR})


# ---------- paper templates ----------
@login_required
def template_list(request, pk=None):
    """Sab teachers dekh sakte hain; banana/badalna/default sirf school admin."""
    school = access.school_of(request.user)
    admin = access.is_school_admin(request.user)
    item = get_object_or_404(school.paper_templates, pk=pk) if pk else None
    if request.method == "POST" and not admin:
        raise PermissionDenied
    action = request.POST.get("action")
    if action == "default":
        key = request.POST.get("key", "")
        if key in dict(paper_templates.choices(school)):
            school.default_template = key
            school.save(update_fields=["default_template"])
        return redirect("template_list")
    if action == "delete" and item:
        item.delete()
        return redirect("template_list")
    form = PaperTemplateForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        t = form.save(commit=False); t.school = school; t.save()
        return redirect("template_list")
    return render(request, "quiz/paper_templates.html", {
        "form": form, "item": item, "admin": admin, "choices": paper_templates.choices(school),
        "default": school.default_template or "simple"})


# ---------- school ke apne presets ----------
@login_required
@access.admin_required
def preset_list(request):
    school = access.school_of(request.user)
    form = SchoolPresetForm(request.POST or None, school=school)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Preset save ho gaya.")
        return redirect("preset_list")
    return render(request, "quiz/presets.html", {"form": form, "items": presets.all_presets(school)[len(presets.PRESETS):]})


@login_required
@access.admin_required
@require_POST
def preset_delete(request, pk):
    get_object_or_404(access.school_of(request.user).presets, pk=pk).delete()
    messages.success(request, "Preset delete ho gaya.")
    return redirect("preset_list")


# ---------- madad (login ke baghair bhi khulta hai) ----------
def help_page(request):
    return render(request, "quiz/help.html", {"faq": helpfaq.FAQ, "video_url": settings.HELP_VIDEO_URL})
