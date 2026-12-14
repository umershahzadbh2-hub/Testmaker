"""Global Library (Book Library Step 3): platform admin (is_staff) ki books jo har school ko nazar aati hain.

Chapters lagana / auto-detect wahi purane book pages karte hain (access.can_manage_book staff ko ijazat deta hai).
"""
from datetime import timedelta
from functools import wraps
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import scans, services, throttle
from .forms import BookForm
from .models import Book, GenerationJob

PER_PAGE = 20
FILTERS = (("class_name", "class"), ("subject_name", "subject"), ("board", "board"))
MSG_BUSY = ("Is kitab par abhi sawal ban rahe hain, is liye delete nahi ho sakti. "
            "Kaam khatam hone dein, ya kitab ko 'Draft' kar dein.")


def staff_required(view):
    """Sirf platform admin (is_staff); baqi sab ko 403."""
    @login_required
    @wraps(view)
    def wrapper(request, *a, **kw):
        if not request.user.is_staff:
            raise PermissionDenied("Yeh page sirf platform admin ke liye hai.")
        return view(request, *a, **kw)
    return wrapper


def is_busy(book):
    """Kisi bhi school ki chalti generation job? (delete se us ki job history mit jati hai).
    Purani 'queued' job jo kabhi shuru hi nahi hui, delete ko hamesha ke liye nahi rokti."""
    for job in book.jobs.filter(status=GenerationJob.RUNNING):
        services.refresh_job_state(job)          # atki hui purani job 'failed' ho jati hai
    fresh = timezone.now() - timedelta(minutes=settings.JOB_TIMEOUT_MINUTES)
    return book.jobs.filter(Q(status=GenerationJob.RUNNING) |
                            Q(status=GenerationJob.QUEUED, created__gte=fresh)).exists()


class GlobalBookForm(forms.ModelForm):
    """Nayi global book (PDF ke saath)."""
    class Meta:
        model = Book
        fields = ["title", "class_name", "subject_name", "board", "status", "file"]
        labels = {"title": "Kitab ka naam", "subject_name": "Subject", "status": "Status", "file": "Book (PDF)"}

    page_count = 0
    clean_file = BookForm.clean_file            # asli PDF, password aur size ke wahi checks

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["subject_name"].required = True      # isi naam se har school ka subject banta hai
        self.fields["status"].initial = Book.DRAFT       # pehle chapters lagayein, phir publish
        if "file" in self.fields:
            self.fields["file"].required = True


class GlobalBookEditForm(GlobalBookForm):
    """Sirf maloomat badalti hai; PDF nahi (warna chapters ke page numbers ghalat ho jate)."""
    class Meta(GlobalBookForm.Meta):
        fields = ["title", "class_name", "subject_name", "board", "status"]


def _global_books():
    return Book.objects.filter(scope=Book.GLOBAL)


@staff_required
def library_list(request):
    if request.method == "POST" and throttle.hit("upload", request.user.pk):
        messages.error(request, throttle.MSG_RATE)
        return redirect("library_list")
    form = GlobalBookForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        b = form.save(commit=False)
        b.owner, b.scope, b.source, b.subject = request.user, Book.GLOBAL, Book.PDF, None
        b.page_count = form.page_count
        b.save()
        messages.success(request, f"Kitab upload ho gayi ({b.page_count} pages). Ab chapters lagayein.")
        return redirect("book_chapters", pk=b.pk)

    qs = _global_books().annotate(nc=Count("chapters")).order_by("-uploaded", "-id")
    chosen, filters = {}, []
    for field, param in FILTERS:
        value = request.GET.get(param, "").strip()
        options = sorted(set(_global_books().exclude(**{field: ""}).values_list(field, flat=True)), key=str.lower)
        if value:
            qs = qs.filter(**{field: value})
            chosen[param] = value
        filters.append({"param": param, "options": options, "value": value})
    term = request.GET.get("q", "").strip()
    if term:
        qs = qs.filter(title__icontains=term)
        chosen["q"] = term
    page = Paginator(qs, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "quiz/library_list.html", {
        "form": form, "items": page.object_list, "page": page, "keep": urlencode(chosen),
        "filters": filters, "q": term, "filtered": bool(chosen)})


@staff_required
def library_edit(request, pk):
    book = get_object_or_404(_global_books(), pk=pk)
    form = GlobalBookEditForm(request.POST or None, instance=book)
    if request.method == "POST" and form.is_valid():
        b = form.save(commit=False)
        b.subject = None                        # global book kisi school ke Subject se bandhi nahi
        b.save()
        messages.success(request, "Kitab save ho gayi.")
        return redirect("library_list")
    return render(request, "quiz/library_edit.html", {"book": book, "form": form})


@staff_required
@require_POST
def library_delete(request, pk):
    book = get_object_or_404(_global_books(), pk=pk)
    if is_busy(book):
        messages.error(request, MSG_BUSY)
        return redirect("library_edit", pk=pk)
    scans.delete_book_files(book)               # PDF aur scan pages ki images
    book.delete()                               # bane hue sawal har school ke bank mein rehte hain
    messages.success(request, "Kitab hata di gayi.")
    return redirect("library_list")
