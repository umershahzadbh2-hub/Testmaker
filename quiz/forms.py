from . import presets, paper_templates
from django import forms
from django.core.validators import MinValueValidator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import validate_password
from .models import PaperTemplate, Subject, Question, Paper, Book, School, SchoolPreset
from pypdf import PdfReader
from . import access, lastsettings, quick, referral, services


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
        fields = ["subject", "title", "class_name", "board", "file"]
        labels = {"subject": "Subject", "title": "Kitab ka naam", "class_name": "Class (optional)",
                  "board": "Board (optional)"}

    def __init__(self, *a, user=None, **kw):
        super().__init__(*a, **kw)
        self.fields["subject"].queryset = access.subjects_for(user)
        self.fields["file"].label = "Book (PDF)"
        self.fields["subject"].required = True     # model mein optional (global/scan), is form mein lazmi
        self.fields["file"].required = True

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
    email = forms.EmailField(label="Email (plan khatam hone ki yaad dehani yahan aati hai)", max_length=254,
                             required=False)
    MAX_LOGO_MB = 2

    class Meta:
        model = School
        fields = ["name", "address", "phone", "logo"]

    def __init__(self, *a, user=None, can_edit_school=True, **kw):
        super().__init__(*a, **kw)
        self.user = user
        self.fields["first_name"].initial = user.first_name
        self.fields["email"].initial = user.email
        if not can_edit_school:
            for f in ("name", "address", "phone", "logo"):
                del self.fields[f]
        self.order_fields(["first_name", "email", "name", "address", "phone", "logo"])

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
        fields = ["first_name"]
        if "email" in self.data:                 # API ne email nahi bheji to purani email na mitay
            self.user.email = self.cleaned_data.get("email", "")
            fields.append("email")
        if commit:
            self.user.save(update_fields=fields)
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

    def __init__(self, *a, book, user=None, **kw):
        if "initial" not in kw:
            initial = {"n_mcq": 10, "marks_mcq": 1, "n_short": 5, "marks_short": 3,
                       "n_long": 2, "marks_long": 5, "language": "same", "difficulty": "mixed",
                       "scope": "whole", "page_from": 1, "page_to": book.page_count}
            last = lastsettings.generate_defaults(user) if user is not None else {}
            initial.update(last)                      # pichli dafa ki tadad, number, zaban, mushkil
            kw["initial"] = initial
            self.remembered = bool(last)
        else:
            self.remembered = False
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


class QuickPaperForm(forms.Form):
    """Quick Paper: kitab + kul marks. Tadad khud tay hoti hai (quick.split_marks), phir GenerateForm hi check karta hai."""
    book = forms.ModelChoiceField(queryset=Book.objects.none(), label="Kitab", empty_label="Kitab chunein")
    total_marks = forms.IntegerField(label="Paper ke kul marks", min_value=quick.MIN_MARKS, max_value=quick.MAX_MARKS,
                                     error_messages={"required": "Kul marks likhein.",
                                                     "min_value": f"Kul marks kam az kam {quick.MIN_MARKS} hon.",
                                                     "max_value": f"Kul marks zyada se zyada {quick.MAX_MARKS} ho sakte hain.",
                                                     "invalid": "Kul marks ginti mein likhein."})
    language = forms.ChoiceField(label="Sawalon ki zaban", choices=GenerateForm.base_fields["language"].choices)
    difficulty = forms.ChoiceField(label="Mushkil", choices=GenerateForm.base_fields["difficulty"].choices)

    def __init__(self, *a, user, **kw):
        if "initial" not in kw:
            kw["initial"] = {"total_marks": 50, "language": "same", "difficulty": "mixed",
                             **lastsettings.quick_defaults(user)}
        super().__init__(*a, **kw)
        self.fields["book"].queryset = access.books_for(user).filter(page_count__gt=0, status=Book.READY).select_related("subject")
        only = list(self.fields["book"].queryset[:2])
        if len(only) == 1:
            self.initial.setdefault("book", only[0].pk)
        self.fields["book"].label_from_instance = lambda b: f"{b.title} ({b.display_subject}, {b.page_count} pages)"

    def clean(self):
        d = super().clean()
        if self.errors:
            return d
        def many(key):                              # web QueryDict aur app JSON dono
            if hasattr(self.data, "getlist"):
                return self.data.getlist(key)
            v = self.data.get(key) or []
            return v if isinstance(v, (list, tuple)) else [v]

        types = [str(t).upper() for t in many("types")] or None
        chapters = [str(c) for c in many("chapters")]
        try:
            counts, marks = quick.split_marks(d["total_marks"], types)
        except ValueError:
            raise forms.ValidationError("Chuni hui qismon se ye marks poore nahi bante. "
                                        "Short 3 aur Long 5 number ka hai; marks badlein ya MCQ bhi chunein.")
        data = {"scope": "selected" if chapters else "whole", "chapters": chapters, "language": d["language"], "difficulty": d["difficulty"]}
        for key, n_f, m_f, _label in GenerateForm.TYPES:
            data[n_f], data[m_f] = counts[key], marks[key]
        gen = GenerateForm(data, book=d["book"])
        if not gen.is_valid():
            msgs = [str(e) for errs in gen.errors.values() for e in errs]
            raise forms.ValidationError(msgs[0] if msgs else "Sawal ki tadad theek nahi.")
        self.counts = counts
        self.params = dict(gen.params, quick=True)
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


class SchoolPresetForm(forms.ModelForm):
    class Meta:
        model = SchoolPreset
        fields = ["name", "n_mcq", "marks_mcq", "n_short", "marks_short", "n_long", "marks_long"]
        labels = {"name": "Preset ka naam", "n_mcq": "MCQ kitne", "marks_mcq": "Har MCQ ke number",
                  "n_short": "Short sawal kitne", "marks_short": "Har short ke number",
                  "n_long": "Long sawal kitne", "marks_long": "Har long ke number"}

    def __init__(self, *a, school, **kw):
        super().__init__(*a, **kw)
        self.instance.school = school
        for f in ("marks_mcq", "marks_short", "marks_long"):
            self.fields[f].min_value = 1
            self.fields[f].validators.append(MinValueValidator(1, "Number 1 ya zyada hon."))
            self.fields[f].widget.attrs["min"] = 1

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        builtin = {p["name"].lower() for p in presets.PRESETS}
        if name.lower() in builtin or self.instance.school.presets.filter(name__iexact=name).exists():
            raise forms.ValidationError("Is naam ka preset pehle se hai.")
        return name

    def clean(self):
        d = super().clean()
        if self.errors:
            return d
        total = d["n_mcq"] + d["n_short"] + d["n_long"]
        if total == 0:
            raise forms.ValidationError("Kam az kam ek qisam ke sawal 1 ya zyada rakhein.")
        if total > settings.MAX_QUESTIONS_PER_JOB:
            raise forms.ValidationError(f"Ek dafa me zyada se zyada {settings.MAX_QUESTIONS_PER_JOB} sawal ban sakte hain.")
        return d


class SignupForm(UserCreationForm):
    """Naye school admin ka signup + optional referral code (Step 20). Web aur API dono yahi istemal karte hain."""
    referral_code = forms.CharField(
        label="Referral code (agar kisi school ne bheja ho)", required=False, max_length=20,
        widget=forms.TextInput(attrs={"autocomplete": "off", "autocapitalize": "characters"}))

    email = forms.EmailField(
        label="Email (optional, plan khatam hone ki yaad dehani ke liye)", required=False, max_length=254)

    def clean_referral_code(self):
        code = referral.normalize(self.cleaned_data.get("referral_code"))
        if code and referral.school_by_code(code) is None:
            raise forms.ValidationError(referral.MSG_BAD_CODE)
        return code

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data.get("email", "")
        if commit:
            user.save()
        return user
