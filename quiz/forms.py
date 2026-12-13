from . import paper_templates
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from .models import PaperTemplate, Subject, Question, Paper, Book, School
from pypdf import PdfReader
from . import access, services


def _drop_online_fields(form):
    """Online test band ho to 'Online test enabled' aur 'Shuffle' fields form se hata do."""
    if not settings.ONLINE_TESTS_ENABLED:
        form.fields.pop("is_online", None)
        form.fields.pop("shuffle", None)


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["name"]


class QuestionForm(forms.ModelForm):
    class Meta:
        model = Question
        fields = ["subject", "qtype", "text", "option_a", "option_b", "option_c", "option_d",
                  "correct", "answer_note", "marks", "difficulty"]
        widgets = {"text": forms.Textarea(attrs={"rows": 3}), "answer_note": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        if user:
            self.fields["subject"].queryset = access.subjects_for(user)

    def clean(self):
        d = super().clean()
        if d.get("qtype") == Question.MCQ:
            if not d.get("option_a") or not d.get("option_b"):
                raise forms.ValidationError("MCQ me kam az kam option A aur B zaroori hain.")
            if not d.get("correct"):
                raise forms.ValidationError("Sahi jawab (A/B/C/D) select karein.")
        return d


class ReviewEditForm(forms.ModelForm):
    """Review ke dauran sawal theek karna (qisam aur subject nahi badalte)."""
    class Meta:
        model = Question
        fields = ["text", "option_a", "option_b", "option_c", "option_d", "correct", "answer_note", "marks"]
        widgets = {"text": forms.Textarea(attrs={"rows": 3}), "answer_note": forms.Textarea(attrs={"rows": 4})}
        labels = {"answer_note": "Model answer / key points"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        if self.instance.qtype != Question.MCQ:
            for f in ("option_a", "option_b", "option_c", "option_d", "correct"):
                del self.fields[f]
        self.fields["marks"].min_value = 1

    def clean_marks(self):
        m = self.cleaned_data["marks"]
        if m < 1:
            raise forms.ValidationError("Marks 1 ya us se zyada hone chahiye.")
        return m

    def clean(self):
        d = super().clean()
        if self.instance.qtype == Question.MCQ and not self.errors:
            opts = {k: (d.get(f"option_{k.lower()}") or "").strip() for k in "ABCD"}
            if not all(opts.values()):
                raise forms.ValidationError("MCQ ke chaaron options (A, B, C, D) likhein.")
            if not d.get("correct"):
                raise forms.ValidationError("Sahi jawab (A/B/C/D) select karein.")
        return d


class _TemplateChoice:
    """Template ka dropdown. API purana data bheje (field na ho) to pehle wala template barqarar rehta hai."""
    def _add_template(self, user):
        school = access.school_of(user)
        self.fields["template_key"] = forms.ChoiceField(
            label="Paper template", required=False, initial=self.instance.template_key,
            choices=[("", "School ka default")] + paper_templates.choices(school))

    def _post_clean(self):
        super()._post_clean()
        if "template_key" in self.data and "template_key" in self.cleaned_data:
            self.instance.template_key = self.cleaned_data["template_key"]


class PaperTemplateForm(forms.ModelForm):
    class Meta:
        model = PaperTemplate
        exclude = ["school"]
        widgets = {"instructions": forms.Textarea(attrs={"rows": 3})}


class PaperForm(_TemplateChoice, forms.ModelForm):
    random_count = forms.IntegerField(
        required=False, min_value=1, label="Ya random questions",
        help_text="Agar neeche se questions select nahi kiye to subject me se itne random questions utha liye jayenge.")
    questions = forms.ModelMultipleChoiceField(
        queryset=Question.objects.none(), required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Paper
        fields = ["title", "exam_name", "subject", "class_name", "exam_date", "instructions",
                  "duration_minutes", "is_online", "shuffle", "questions"]
        widgets = {"instructions": forms.Textarea(attrs={"rows": 2}),
                   "exam_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        self.fields["subject"].queryset = access.subjects_for(user)
        _drop_online_fields(self)
        self._add_template(user)
        self.fields["questions"].queryset = access.questions_for(user).filter(approved=True).select_related("subject")
        self.fields["questions"].label_from_instance = lambda q: f"[{q.subject}] [{q.get_qtype_display()}, {q.marks} marks] {q.text[:90]}"


class BookForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = ["subject", "title", "file"]

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        self.fields["subject"].queryset = access.subjects_for(user)
        self.fields["file"].label = "Book (PDF)"

    page_count = 0

    def clean_file(self):
        f = self.cleaned_data["file"]
        if not f.name.lower().endswith(".pdf"):
            raise forms.ValidationError("Sirf PDF file upload karein.")
        limit_mb = settings.MAX_UPLOAD_PDF_MB
        if f.size > limit_mb * 1024 * 1024:
            raise forms.ValidationError(f"File bohat bari hai. {limit_mb:g} MB tak ki PDF upload karein.")
        f.seek(0)
        if f.read(1024).lstrip(b"\x00\t\r\n ")[:5] != b"%PDF-":
            raise forms.ValidationError("Yeh asli PDF file nahi lagti. Sahi PDF upload karein.")
        f.seek(0)
        try:
            reader = PdfReader(f)
            if reader.is_encrypted:
                raise forms.ValidationError(
                    "Yeh PDF password-protected hai. Pehle password hata kar (unlock karke) dobara upload karein.")
            n = len(reader.pages)
        except forms.ValidationError:
            raise
        except Exception:
            raise forms.ValidationError("PDF parh nahi saka (file kharab ya adhoori ho sakti hai). Dusri copy upload karein.")
        if n < 1:
            raise forms.ValidationError("Is PDF mein koi page nahi hai.")
        f.seek(0)
        self.page_count = n
        return f


class ProfileForm(forms.ModelForm):
    """Teacher ka naam (sab) aur School ki maloomat (sirf school admin)."""
    first_name = forms.CharField(label="Teacher name", max_length=150, required=False)
    MAX_LOGO_MB = 2

    class Meta:
        model = School
        fields = ["name", "address", "phone", "logo"]

    def __init__(self, *a, user=None, can_edit_school=True, **kw):
        super().__init__(*a, **kw)
        self.user = user
        self.fields["first_name"].initial = user.first_name
        if not can_edit_school:
            for f in ("name", "address", "phone", "logo"):
                del self.fields[f]
        self.order_fields(["first_name", "name", "address", "phone", "logo"])

    def clean_logo(self):
        f = self.cleaned_data.get("logo")
        # f naya upload hota hai to UploadedFile, warna purani FieldFile ya False (clear)
        if f and hasattr(f, "content_type"):
            if f.size > self.MAX_LOGO_MB * 1024 * 1024:
                raise forms.ValidationError(f"Logo {self.MAX_LOGO_MB} MB se chhota hona chahiye.")
            if f.content_type not in ("image/png", "image/jpeg", "image/webp"):
                raise forms.ValidationError("Sirf PNG, JPG ya WebP logo upload karein.")
        return f

    def save(self, commit=True):
        school = super().save(commit=commit)
        self.user.first_name = self.cleaned_data.get("first_name", "")
        if commit:
            self.user.save(update_fields=["first_name"])
        return school


class TeacherForm(forms.Form):
    """School admin naya teacher account banata hai (username + aarzi password)."""
    username = forms.CharField(max_length=150)
    first_name = forms.CharField(label="Teacher name", max_length=150, required=False)
    password = forms.CharField(label="Aarzi password", widget=forms.TextInput,
                               help_text="Teacher pehli dafa login kar ke isay badal sakta hai.")

    def clean_username(self):
        u = self.cleaned_data["username"].strip()
        User = get_user_model()
        try:
            User._meta.get_field("username").run_validators(u)
        except forms.ValidationError:
            raise forms.ValidationError("Username mein sirf huroof, number aur @ . + - _ ho sakte hain.")
        if User.objects.filter(username__iexact=u).exists():
            raise forms.ValidationError("Yeh username pehle se maujood hai. Doosra chunein.")
        return u

    def clean_password(self):
        pw = self.cleaned_data["password"]
        try:
            validate_password(pw)
        except forms.ValidationError as e:
            raise forms.ValidationError("Password kamzor hai: " + " ".join(e.messages))
        return pw


class GenerateForm(forms.Form):
    """Kitab se sawal banane ki request: tadad, har sawal ke number, aur kitab ka hissa."""
    SCOPES = [("whole", "Poori kitab"), ("first_half", "Kitab ka pehla aadha"),
              ("second_half", "Kitab ka doosra aadha"), ("selected", "Chune hue chapters"),
              ("pages", "Page range")]
    TYPES = [("MCQ", "n_mcq", "marks_mcq", "MCQ"), ("SHORT", "n_short", "marks_short", "Short sawal"),
             ("LONG", "n_long", "marks_long", "Long sawal")]

    n_mcq = forms.IntegerField(required=False, min_value=0)
    marks_mcq = forms.IntegerField(required=False, min_value=1)
    n_short = forms.IntegerField(required=False, min_value=0)
    marks_short = forms.IntegerField(required=False, min_value=1)
    n_long = forms.IntegerField(required=False, min_value=0)
    marks_long = forms.IntegerField(required=False, min_value=1)
    language = forms.ChoiceField(choices=[("same", "Book wali zaban"), ("urdu", "Urdu"), ("english", "English")])
    difficulty = forms.ChoiceField(choices=[("mixed", "Mixed"), ("easy", "Easy"), ("medium", "Medium"), ("hard", "Hard")])
    scope = forms.ChoiceField(choices=SCOPES)
    chapters = forms.ModelMultipleChoiceField(queryset=None, required=False, widget=forms.CheckboxSelectMultiple)
    page_from = forms.IntegerField(required=False, min_value=1)
    page_to = forms.IntegerField(required=False, min_value=1)

    def __init__(self, *a, book, **kw):
        kw.setdefault("initial", {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3,
                                  "n_long": 2, "marks_long": 5, "language": "same", "difficulty": "mixed",
                                  "scope": "whole", "page_from": 1, "page_to": book.page_count})
        super().__init__(*a, **kw)
        self.book = book
        self.fields["chapters"].queryset = book.chapters.all()

    def clean(self):
        d = super().clean()
        if self.errors:
            return d
        counts, marks = {}, {}
        for key, n_f, m_f, label in self.TYPES:
            n, m = d.get(n_f) or 0, d.get(m_f) or 0
            if n and not m:
                self.add_error(m_f, f"{label} ke number (marks) likhein.")
            counts[key], marks[key] = n, m
        if self.errors:
            return d
        total_q = sum(counts.values())
        if total_q == 0:
            raise forms.ValidationError("Kam az kam ek qisam ke sawal 1 ya zyada rakhein.")
        limit = settings.MAX_QUESTIONS_PER_JOB
        if total_q > limit:
            raise forms.ValidationError(f"Ek dafa me zyada se zyada {limit} sawal ban sakte hain (aap ne {total_q} likhe).")
        chapters = [{"id": c.pk, "title": c.title, "start": c.start_page, "end": c.end_page}
                    for c in self.book.chapters.all()]
        ranges, err = services.resolve_scope(
            chapters, self.book.page_count, d["scope"], [c.pk for c in d.get("chapters") or []],
            d.get("page_from"), d.get("page_to"))
        if err:
            raise forms.ValidationError(err)
        self.params = {
            "counts": counts, "marks": marks, "scope": d["scope"], "ranges": ranges,
            "chapter_ids": [r["chapter_id"] for r in ranges if r["chapter_id"]],
            "language": d["language"], "difficulty": d["difficulty"],
            "total_questions": total_q, "total_marks": sum(counts[k] * marks[k] for k in counts),
            "total_pages": sum(r["end"] - r["start"] + 1 for r in ranges)}
        return d


_DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class PaperBuildForm(_TemplateChoice, forms.ModelForm):
    """Review ke baad paper banane ke fields."""
    class Meta:
        model = Paper
        fields = ["title", "exam_name", "class_name", "exam_date", "duration_minutes", "instructions"]
        widgets = {"instructions": forms.Textarea(attrs={"rows": 3}), "exam_date": _DATE}

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        if user:
            self._add_template(user)


class PaperEditForm(_TemplateChoice, forms.ModelForm):
    """Paper ke sab fields (purane papers ki class aur date bhi yahan se badal sakte hain)."""
    class Meta:
        model = Paper
        fields = ["title", "exam_name", "subject", "class_name", "exam_date", "duration_minutes", "instructions",
                  "is_online", "shuffle"]
        widgets = {"instructions": forms.Textarea(attrs={"rows": 3}), "exam_date": _DATE}

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        self.fields["subject"].queryset = access.subjects_for(user)
        _drop_online_fields(self)
        self._add_template(user)
