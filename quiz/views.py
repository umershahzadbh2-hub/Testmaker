import json, logging, mimetypes, random, re
from functools import wraps
from itertools import groupby
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction
from django.utils.html import format_html
from django.db.models import Count, Sum, Case, When, IntegerField, F, Q
from django.core.paginator import Paginator
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse, JsonResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from urllib.parse import urlencode
from django.utils import timezone
from django.views.decorators.http import require_POST

from django.conf import settings
from . import paper_lang, paper_templates
from .forms import PaperTemplateForm, SubjectForm, QuestionForm, PaperForm, BookForm, ProfileForm, GenerateForm, ReviewEditForm, PaperBuildForm, PaperEditForm
from .models import Book, Question, Paper, Attempt, Answer, Profile, Chapter, GenerationJob, Notification
from .forms import TeacherForm, QuickPaperForm, SchoolPresetForm, SignupForm
from . import access, aiusage, billing, dashboard as ops, helpfaq, library, onboarding, presets, qbank, qbank_io, quick, referral, scans, services, throttle

log = logging.getLogger(__name__)

LIST_PER_PAGE = 20      # lambi lists (questions, papers, books) page par itne


def client_ip(request):
    """Signup ka IP (referral ke misuse ka pata lagane ke liye). Proxy ke peeche X-Forwarded-For ka pehla hissa."""
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
    return fwd or request.META.get("REMOTE_ADDR") or None


def signup(request):
    # ?ref=CODE wala link kholne par code pehle se bhara aata hai
    initial = {"referral_code": request.GET.get("ref", "")[:20]}
    form = SignupForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            school = access.school_of(user)        # naya school yahin banta hai (user uska admin)
            try:
                referral.attach(school, form.cleaned_data.get("referral_code"), ip=client_ip(request))
            except ValueError as e:                # code abhi abhi hat gaya ho wagairah: signup na rukay
                log.info("referral attach nahi hua: %s", e)
        login(request, user)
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


def paper_language(paper, requested=""):
    """'en' | 'ur' | 'bi': ?lang= ho to wahi, warna sawalon mein zyada Urdu ho to 'ur', warna 'en'."""
    lang = paper_lang.normalize(requested)
    if lang:
        return lang
    return paper_lang.detect([q.text for q in paper.ordered_questions()])


def _paper_layout(paper, lang="en"):
    from .layout import build_sections, totals
    paper.tpl = tpl = paper_templates.resolve(paper, access.school_of(paper.owner))
    titles = {"MCQ": tpl["mcq_title"], "SHORT": tpl["short_title"], "LONG": tpl["long_title"]}
    sections = build_sections(paper.ordered_questions(), settings.SHORT_LINES_PER_MARK, settings.LONG_LINES_PER_MARK,
                              titles)
    paper_lang.apply(sections, lang)
    return sections, totals(sections)


@login_required
def paper_print(request, pk):
    paper = get_object_or_404(access.papers_for(request.user), pk=pk)
    lang = paper_language(paper, request.GET.get("lang"))
    sections, tot = _paper_layout(paper, lang)
    prof = access.school_of(request.user)
    return render(request, "quiz/paper_print.html", {
        "prof": prof, "teacher_name": paper.owner.first_name, "paper": paper, "L": paper_lang.labels(lang),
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
    """Teen tabs: Global Library, School Books, Meri Books. Teacher ka upload 'Meri', admin ka 'School' book banta hai."""
    user = request.user
    visible = access.books_for(user).exclude(status=Book.DRAFT, scope__in=[Book.SCHOOL, Book.PERSONAL])   # adhoori scan draft yahan nahi
    # global library ho to bina subject wala school bhi list dekh sake
    if not access.subjects_for(user).exists() and not visible.exists():
        messages.info(request, "Pehle ek subject banayein.")
        return redirect("subjects")
    admin = access.is_school_admin(user)
    scope = Book.SCHOOL if admin else Book.PERSONAL
    if request.method == "POST" and throttle.hit("upload", user.pk):
        messages.error(request, throttle.MSG_RATE)
        return redirect("book_list")
    form = BookForm(request.POST or None, request.FILES or None, user=user)
    if request.method == "POST" and form.is_valid():
        limit_msg = billing.check_add_book(access.school_of(user))
        if limit_msg:
            messages.error(request, limit_msg)
            return redirect("book_list")
        b = form.save(commit=False)
        b.owner, b.scope, b.page_count = user, scope, form.page_count
        b.save()
        messages.success(request, f"Kitab upload ho gayi ({b.page_count} pages).")
        return redirect("book_detail", pk=b.pk)

    tabs = [("global", Book.GLOBAL, "🌐 Global Library"), ("school", Book.SCHOOL, "🏫 School Books"),
            ("mine", Book.PERSONAL, "👤 Meri / Teachers ki" if admin else "👤 Meri Books")]
    by_key = {key: value for key, value, _ in tabs}
    tab = request.GET.get("tab", "")
    if tab not in by_key:       # pehla tab jis mein kitab ho
        tab = next((k for k in ("school", "global", "mine") if visible.filter(scope=by_key[k]).exists()),
                   "school" if admin else "mine")
    in_tab = visible.filter(scope=by_key[tab])
    classes = sorted(set(in_tab.exclude(class_name="").values_list("class_name", flat=True)), key=str.lower)
    subjects = sorted({a or b for a, b in in_tab.values_list("subject__name", "subject_name") if a or b}, key=str.lower)

    qs, chosen = in_tab, {"tab": tab}
    term = request.GET.get("q", "").strip()
    cls, subject = request.GET.get("class", "").strip(), request.GET.get("subject", "").strip()
    if term:
        qs, chosen["q"] = qs.filter(title__icontains=term), term
    if cls:
        qs, chosen["class"] = qs.filter(class_name=cls), cls
    if subject:
        qs = qs.filter(Q(subject__name__iexact=subject) | Q(subject__isnull=True, subject_name__iexact=subject))
        chosen["subject"] = subject

    mine = Q(questions__owner__profile__school=access.school_of(user))    # doosre school ke sawal na ginen
    items = qs.select_related("subject", "owner").annotate(nq=Count("questions", filter=mine)).order_by("-uploaded", "-id")
    page = Paginator(items, LIST_PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "quiz/book_list.html", {
        "drafts": scans.drafts_for(user)[:10],
        "form": form, "items": page.object_list, "page": page, "keep": urlencode(chosen),
        "tabs": [(k, label) for k, _, label in tabs], "tab": tab, "q": term, "cls": cls, "subject": subject,
        "classes": classes, "subjects": subjects, "filtered": bool(term or cls or subject),
        "has_subjects": access.subjects_for(user).exists()})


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
        "jobs": access.jobs_for(user).filter(book=book)[:5] if user else [],
        "can_edit": bool(user) and access.can_manage_book(user, book),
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
        messages.info(request, "Pehle ek kitab upload karein.")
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
    block = scans.generate_block_reason(book)
    if block:
        messages.error(request, block)
        return redirect("book_detail", pk=pk)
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
def book_viewer(request, pk):
    """Book ke pages dekhna (Step 7): sawal ke 'pages 3-7' ko asal page se milane ke liye.
    PDF book: PDF usi page par khulti hai. Scan book: ?pages=3-7 se wohi pages bade, warna sab pages ke thumbnail.
    Access wohi books_for (doosre school ki book par 404); images book_page_image se (login + access check)."""
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    m = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s*$", request.GET.get("pages", "")) or re.match(r"^\s*(\d+)()\s*$", request.GET.get("pages", ""))
    lo = int(m.group(1)) if m else 0
    hi = int(m.group(2) or lo) if m else 0
    if book.source != Book.SCAN:
        if not book.file:
            raise Http404("File nahi mili.")
        url = reverse("book_file", args=[book.pk]) + (f"#page={lo}" if lo else "")
        return redirect(url)
    qs = book.pages.all()
    shown = bool(lo)
    if shown:
        qs = qs.filter(number__gte=lo, number__lte=max(hi, lo))[:20]       # ek dafa mein 20 se zyada bade page nahi
    return render(request, "quiz/book_viewer.html", {"book": book, "pages": list(qs), "shown": shown, "lo": lo, "hi": max(hi, lo)})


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


def _managed_book(request, pk):
    """Book jo nazar aati ho (warna 404) aur jise badalne ki ijazat ho (warna 403)."""
    book = get_object_or_404(access.books_for(request.user), pk=pk)
    access.require_manage_book(request.user, book)
    return book


@login_required
@require_POST
def book_delete(request, pk):
    book = _managed_book(request, pk)
    if book.scope == Book.GLOBAL and library.is_busy(book):
        messages.error(request, library.MSG_BUSY)
        return redirect("book_detail", pk=pk)
    scans.delete_book_files(book)       # PDF aur scan pages ki images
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
    return render(request, "quiz/book_chapters.html", {"book": book, "chapters": book.chapters.all(),
                                                       "can_edit": access.can_manage_book(request.user, book)})


@login_required
@require_POST
def chapter_add(request, pk):
    book = _managed_book(request, pk)
    title, start, end, err = _read_chapter_post(request, book)
    if err:
        messages.error(request, err)
    else:
        Chapter.objects.create(book=book, title=title, start_page=start, end_page=end)
        _renumber_chapters(book)
        messages.success(request, "Chapter add ho gaya.")
    return redirect("book_chapters", pk=pk)


@login_required
@require_POST
def chapter_edit(request, pk, cid):
    book = _managed_book(request, pk)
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
@require_POST
def chapter_delete(request, pk, cid):
    book = _managed_book(request, pk)
    get_object_or_404(Chapter, pk=cid, book=book).delete()
    _renumber_chapters(book)
    return redirect("book_chapters", pk=pk)


@login_required
@require_POST
def chapters_detect(request, pk):
    book = _managed_book(request, pk)
    try:
        first = int(request.POST.get("first_page", 1))
    except ValueError:
        first = 1
    first = min(max(first, 1), max(book.page_count, 1))
    found, source = services.detect_chapters(book, first, request.user)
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
            paper.owner, paper.subject, paper.source_job = request.user, job.book.subject_for(request.user), job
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


@login_required
@require_POST
def math_preview(request):
    """Likhte waqt formula/chemistry ka preview (sawal ka form). Wohi renderer jo print aur PDF mein hai."""
    from . import mathtext
    return JsonResponse({"html": mathtext.to_html(request.POST.get("text", "")[:3000])})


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


# ---------- plan expiry ki yaad dehani (Step 21) ----------
@login_required
@access.admin_required
@require_POST
def notice_read(request, pk):
    """Banner band karo (sirf apne school ka)."""
    note = get_object_or_404(Notification, pk=pk, school=access.school_of(request.user))
    if note.read_at is None:
        Notification.objects.filter(pk=note.pk, read_at__isnull=True).update(read_at=timezone.now())
    return redirect(_safe_next(request, reverse("dashboard")))


# ---------- referral (Step 20, sirf school admin) ----------
@login_required
@access.admin_required
def referral_page(request):
    """School ka referral code, share link aur ab tak bulaye hue schools."""
    school = access.school_of(request.user)
    info = referral.summary(school)
    link = request.build_absolute_uri(reverse("signup")) + "?" + urlencode({"ref": info["code"]})
    return render(request, "quiz/referral.html", {"info": info, "link": link})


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


# ---------- scan pages (Book Library Step 5): JSON, session login + CSRF. Asli kaam quiz/scans.py mein ----------
def _scan_json(*methods):
    def deco(view):
        @login_required
        @wraps(view)
        def wrapper(request, *a, **kw):
            if request.method not in methods:
                resp = JsonResponse({"ok": False, "error": "Yeh tareeqa is address par nahi chalta."}, status=405)
                resp["Allow"] = ", ".join(methods)
                return resp
            try:
                payload, status = view(request, *a, **kw)
                resp = JsonResponse({"ok": True, **payload}, status=status)
            except scans.ScanError as e:
                resp = JsonResponse({"ok": False, "error": e.message, "code": e.code, **e.extra}, status=e.status)
            resp["Cache-Control"] = "private, no-store"
            return resp
        return wrapper
    return deco


def _scan_url(pk):
    return lambda number: reverse("book_page_image", args=[pk, number])


def _scan_throttle(request, scope):
    """Upload par hadd (Step 10): teacher app wali hi hadd aur wahi ginti. Paar ho to 429 + retry_after."""
    wait = throttle.hit(scope, request.user.pk)
    if wait:
        raise scans.ScanError(throttle.MSG_RATE, 429, "rate_limited", retry_after=wait)


def _scan_data(request):
    if (request.META.get("CONTENT_TYPE") or "").startswith("application/json"):
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise scans.ScanError("Bheja hua data samajh nahi aaya.", 400, "bad_json")
        if not isinstance(body, dict):
            raise scans.ScanError("Bheja hua data samajh nahi aaya.", 400, "bad_json")
        return body
    data = request.POST.dict()
    if "order" in request.POST:
        data["order"] = request.POST.getlist("order") if len(request.POST.getlist("order")) > 1 \
            else [x for x in request.POST["order"].split(",") if x.strip()]
    return data


@_scan_json("GET", "POST")
def scan_books(request):
    """GET: meri adhoori scan books. POST: nayi draft scan book."""
    if request.method == "POST":
        _scan_throttle(request, "scan_book")
        return scans.create_from_data(request.user, _scan_data(request))
    return scans.drafts_payload(request.user), 200


@_scan_json("GET", "POST")
def scan_pages(request, pk):
    """GET: pages ki list. POST: ek page upload (field 'image', optional 'number')."""
    if request.method == "POST":
        _scan_throttle(request, "scan_page")
        return scans.upload_page(request.user, pk, request.FILES, request.POST, _scan_url(pk))
    return scans.pages_payload(request.user, pk, _scan_url(pk)), 200


@_scan_json("POST", "DELETE")
def scan_page(request, pk, number):
    """POST: page badlo (nayi image). DELETE: page hatao."""
    if request.method == "DELETE":
        return scans.delete_from_request(request.user, pk, number)
    _scan_throttle(request, "scan_page")
    return scans.replace_from_request(request.user, pk, number, request.FILES, _scan_url(pk))


@_scan_json("POST")
def scan_reorder(request, pk):
    return scans.reorder_from_data(request.user, pk, _scan_data(request).get("order"), _scan_url(pk))


@_scan_json("POST")
def scan_finish(request, pk):
    return scans.finish_from_request(request.user, pk)


@login_required
def book_page_image(request, pk, number):
    """Scan page ki image, sirf login aur access check ke baad (public link nahi)."""
    try:
        return scans.serve_image(request, request.user, pk, number)
    except scans.ScanError as e:
        raise Http404(e.message)


@login_required
def scan_new(request):
    """Camera se scan (Book Library Step 6): naya draft ya ?book=<id> se adhoori book jaari rakhna. Asli kaam JS + scan APIs."""
    user = request.user
    book = None
    if request.GET.get("book", "").isdigit():
        try:
            book = scans.book_for_pages(user, int(request.GET["book"]))
        except scans.ScanError as e:
            raise Http404(e.message)
        if book.status != Book.DRAFT:
            messages.info(request, "Yeh book mukammal ho chuki hai.")
            return redirect("book_detail", pk=book.pk)
    scope = book.scope if book else scans.default_scope(user)
    if not book and request.GET.get("scope") == Book.GLOBAL and user.is_staff:
        scope = Book.GLOBAL
    config = {
        "books_base": reverse("book_list"), "scan_books_url": reverse("scan_books"), "scan_new_url": reverse("scan_new"),
        "scope": scope, "book": scans.book_dict(book) if book else None,
        "subjects": [{"id": s.pk, "name": s.name} for s in access.subjects_for(user)],
        "limits": scans.limits()}
    return render(request, "quiz/scan_new.html", {"config": config})
