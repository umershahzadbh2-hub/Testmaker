import uuid, random, string
from django.conf import settings
from django.db import models
from django.utils import timezone


def short_code():
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=6))


class Subject(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


def book_page_path(instance, filename):
    """Scan page ki file: book ke folder mein, naam andaza na lag sake."""
    return f"book_pages/{instance.book_id}/{uuid.uuid4().hex}.webp"


class Book(models.Model):
    # kis ko nazar aaye (access rules quiz/access.py mein)
    GLOBAL, SCHOOL, PERSONAL = "global", "school", "personal"
    SCOPES = [(GLOBAL, "Global library"), (SCHOOL, "School book"), (PERSONAL, "My book")]
    PDF, SCAN = "pdf", "scan"
    SOURCES = [(PDF, "PDF"), (SCAN, "Scan")]
    DRAFT, READY = "draft", "ready"
    STATUSES = [(DRAFT, "Draft"), (READY, "Ready")]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    # global book kisi school ke Subject se bandhi nahi hoti (subject_name use hota hai)
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to="books/", blank=True)     # scan book mein khali
    scope = models.CharField(max_length=10, choices=SCOPES, default=SCHOOL, db_index=True)
    class_name = models.CharField("Class", max_length=50, blank=True)
    board = models.CharField(max_length=80, blank=True)
    subject_name = models.CharField(max_length=100, blank=True)
    source = models.CharField(max_length=4, choices=SOURCES, default=PDF)
    status = models.CharField(max_length=5, choices=STATUSES, default=READY)
    page_count = models.PositiveIntegerField(default=0)
    uploaded = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded"]

    def __str__(self):
        return self.title

    @property
    def display_subject(self):
        return self.subject.name if self.subject_id else self.subject_name

    def subject_for(self, user):
        """Is book se sawal/paper banate waqt user ke school ka Subject.
        Global book (ya bina subject wali) ke liye naam se dhoondta hai, na mile to banata hai."""
        if self.subject_id and self.scope != self.GLOBAL:
            return self.subject
        from .access import subjects_for
        name = (self.subject_name or (self.subject.name if self.subject_id else "")).strip() or "General"
        return (subjects_for(user).filter(name__iexact=name).order_by("pk").first()
                or Subject.objects.create(owner=user, name=name))

    def chapter_overlap(self, start, end, exclude_pk=None):
        """Koi aisa chapter jis ke pages [start, end] se takrate hon (warna None)."""
        qs = self.chapters.filter(start_page__lte=end, end_page__gte=start)
        if exclude_pk:
            qs = qs.exclude(pk=exclude_pk)
        return qs.first()


class BookPage(models.Model):
    """Scan ki hui book ka ek page (WebP image)."""
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="pages")
    number = models.PositiveIntegerField()
    image = models.ImageField(upload_to=book_page_path)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    size = models.PositiveIntegerField("Size (bytes)", default=0)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["book", "number"], name="uniq_page_number_per_book")]

    def __str__(self):
        return f"{self.book} - page {self.number}"


class Chapter(models.Model):
    """Kitab ka ek chapter: PDF ke pages ki range (1 se shuru hone wale PDF page numbers)."""
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="chapters")
    title = models.CharField(max_length=200)
    start_page = models.PositiveIntegerField()
    end_page = models.PositiveIntegerField()
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "start_page"]

    def __str__(self):
        return f"{self.title} (p. {self.start_page}-{self.end_page})"

    @property
    def page_count(self):
        return max(0, self.end_page - self.start_page + 1)

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.start_page and self.end_page and self.start_page > self.end_page:
            raise ValidationError("Start page, end page se bara nahi ho sakta.")
        total = getattr(self.book, "page_count", 0) if self.book_id else 0
        if total and (self.start_page < 1 or self.end_page > total):
            raise ValidationError(f"Pages 1 se {total} ke darmiyan honay chahiye.")


class GenerationJob(models.Model):
    """AI se sawal banane ka ek kaam (request): parameters, progress aur nateeja."""
    QUEUED, RUNNING, DONE, FAILED, CANCELLED = "queued", "running", "done", "failed", "cancelled"
    STATUS = [(QUEUED, "Queued"), (RUNNING, "Running"), (DONE, "Done"),
              (FAILED, "Failed"), (CANCELLED, "Cancelled")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="jobs")
    # counts aur marks per type, chapter ids, language, difficulty
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default=QUEUED)
    done_steps = models.PositiveIntegerField(default=0)
    total_steps = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True)
    cancel_requested = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    started = models.DateTimeField(null=True, blank=True)
    finished = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"Job #{self.pk} - {self.book} ({self.status})"

    @property
    def percent(self):
        return min(100, round(100 * self.done_steps / self.total_steps)) if self.total_steps else 0

    @property
    def is_active(self):
        return self.status in (self.QUEUED, self.RUNNING)


class Question(models.Model):
    MCQ, SHORT, LONG = "MCQ", "SHORT", "LONG"
    TYPES = [(MCQ, "MCQ"), (SHORT, "Short answer"), (LONG, "Long answer")]
    LEVELS = [("E", "Easy"), ("M", "Medium"), ("H", "Hard")]
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    qtype = models.CharField("Type", max_length=5, choices=TYPES, default=MCQ)
    text = models.TextField("Question")
    option_a = models.CharField(max_length=300, blank=True)
    option_b = models.CharField(max_length=300, blank=True)
    option_c = models.CharField(max_length=300, blank=True)
    option_d = models.CharField(max_length=300, blank=True)
    correct = models.CharField(max_length=1, blank=True,
                               choices=[("A", "A"), ("B", "B"), ("C", "C"), ("D", "D")])
    answer_note = models.TextField("Model answer / key points (short and long)", blank=True)
    marks = models.PositiveIntegerField(default=1)
    difficulty = models.CharField(max_length=1, choices=LEVELS, default="M")
    book = models.ForeignKey(Book, null=True, blank=True, on_delete=models.SET_NULL, related_name="questions")
    chapter = models.ForeignKey(Chapter, null=True, blank=True, on_delete=models.SET_NULL, related_name="questions")
    generation = models.ForeignKey(GenerationJob, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="questions")
    source_pages = models.CharField(max_length=30, blank=True)
    approved = models.BooleanField(default=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.text[:60]

    @property
    def options(self):
        return [(k, v) for k, v in
                (("A", self.option_a), ("B", self.option_b), ("C", self.option_c), ("D", self.option_d)) if v]


class Paper(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    exam_name = models.CharField("Exam / Term (optional)", max_length=100, blank=True,
                                 help_text="Misal: Monthly Test, Mid Term, Final Exam. Paper ke header me dikhega.")
    class_name = models.CharField("Class / Section", max_length=50, blank=True, help_text="Misal: Class 5 - A")
    exam_date = models.DateField("Exam date", null=True, blank=True)
    instructions = models.TextField(blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    is_online = models.BooleanField("Online test enabled", default=True)
    shuffle = models.BooleanField("Shuffle questions for each student", default=False)
    code = models.CharField(max_length=10, unique=True, default=short_code)
    template_key = models.CharField(max_length=20, blank=True)
    questions = models.ManyToManyField(Question, blank=True)
    # sawalon ki tarteeb (question ids ki list); khali ho to type phir chapter ke hisaab se
    question_order = models.JSONField(default=list, blank=True)
    # jis GenerationJob se paper bana (target marks ka muqabla karne ke liye)
    source_job = models.ForeignKey(GenerationJob, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="papers")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.title

    SECTIONS = [("MCQ", "Section A: MCQs"), ("SHORT", "Section B: Short questions"), ("LONG", "Section C: Long questions")]

    def ordered_questions(self):
        """Paper ke sawal: pehle MCQ, Short, Long; har section mein teacher ki tarteeb, warna chapter phir id."""
        rank = {k: i for i, (k, _) in enumerate(self.SECTIONS)}
        pos = {qid: i for i, qid in enumerate(self.question_order or [])}
        far = 10 ** 9
        return sorted(self.questions.select_related("chapter"), key=lambda q: (
            rank.get(q.qtype, 9), pos.get(q.id, far), q.chapter.order if q.chapter_id else far, q.id))

    def sections(self):
        """[{code, label, items, marks}] sirf woh sections jin mein sawal hon."""
        qs = self.ordered_questions()
        out = []
        for code, label in self.SECTIONS:
            items = [q for q in qs if q.qtype == code]
            if items:
                out.append({"code": code, "label": label, "items": items, "marks": sum(q.marks for q in items)})
        return out

    def save_order(self, ids=None):
        self.question_order = list(ids) if ids is not None else [q.id for q in self.ordered_questions()]
        self.save(update_fields=["question_order"])

    @property
    def target_marks(self):
        return (self.source_job.params or {}).get("total_marks") if self.source_job_id else None

    @property
    def total_marks(self):
        return sum(q.marks for q in self.questions.all())

    @property
    def gradable_marks(self):
        return sum(q.marks for q in self.questions.all() if q.qtype == Question.MCQ)


class Attempt(models.Model):
    paper = models.ForeignKey(Paper, on_delete=models.CASCADE, related_name="attempts")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    student_name = models.CharField(max_length=120)
    roll_no = models.CharField(max_length=40, blank=True)
    started = models.DateTimeField(default=timezone.now)
    finished = models.BooleanField(default=False)
    score = models.FloatField(default=0)
    total = models.FloatField(default=0)

    class Meta:
        ordering = ["-started"]

    @property
    def percent(self):
        return round(100 * self.score / self.total, 1) if self.total else 0

    def seconds_left(self):
        end = self.started + timezone.timedelta(minutes=self.paper.duration_minutes)
        return max(0, int((end - timezone.now()).total_seconds()))


class Answer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    choice = models.CharField(max_length=1, blank=True)
    text = models.TextField(blank=True)
    is_correct = models.BooleanField(default=False)


class School(models.Model):
    """School: naam, logo, address, phone (paper header mein). Kai teachers ek School share karte hain."""
    name = models.CharField("School / Institute name", max_length=150)
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    logo = models.ImageField(upload_to="logos/", blank=True)
    default_template = models.CharField(max_length=20, blank=True)
    # Is school ki apni Gemini keys (encrypted, ek line mein ek). Khali ho to global GEMINI_API_KEY use hoti hai.
    gemini_key_enc = models.TextField(blank=True, editable=False)
    # Referral (Step 20): is school ka apna code. Pehli baar zaroorat par khud ban jata hai (quiz/referral.py).
    referral_code = models.CharField(max_length=12, unique=True, null=True, blank=True, editable=False)
    created = models.DateTimeField(auto_now_add=True)
    # Admin app se poora school block: None = chalu; list = is block se band hue users
    blocked_users = models.JSONField(null=True, blank=True, editable=False)

    def __str__(self):
        return self.name

    MAX_GEMINI_KEYS = 10

    @property
    def gemini_api_keys(self):
        """Decrypt ki hui keys ki list (khali agar na hon ya parhi na ja sakein)."""
        from . import secrets_box
        keys = secrets_box.decrypt(self.gemini_key_enc).split()
        for k in keys:                      # logs mein har key alag se chhupe
            secrets_box.remember(k)
        return keys

    @gemini_api_keys.setter
    def gemini_api_keys(self, values):
        from . import secrets_box
        keys = list(dict.fromkeys(v.strip() for v in values if v and v.strip()))[:self.MAX_GEMINI_KEYS]
        for k in keys:
            secrets_box.remember(k)
        self.gemini_key_enc = secrets_box.encrypt("\n".join(keys))

    @property
    def gemini_api_key(self):
        """Pehli key ("" agar na ho)."""
        keys = self.gemini_api_keys
        return keys[0] if keys else ""

    @gemini_api_key.setter
    def gemini_api_key(self, value):
        """Sari keys hata kar sirf yeh ek rakho ("" = sab hata do)."""
        self.gemini_api_keys = [value]

    @property
    def has_own_gemini_key(self):
        return bool(self.gemini_key_enc)

    @property
    def institute_name(self):
        """Print aur PDF templates isi naam se header likhte hain."""
        return self.name


class Profile(models.Model):
    """User ki profile: kis School ka hai aur role kya hai. (institute_name/address/phone/logo purane
    fields hain; ab School mein rakhe jate hain.)"""
    ADMIN, TEACHER = "admin", "teacher"
    ROLES = [(ADMIN, "School admin"), (TEACHER, "Teacher")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.SET_NULL, related_name="members")
    role = models.CharField(max_length=10, choices=ROLES, default=ADMIN)
    institute_name = models.CharField("School / Institute name", max_length=150, blank=True)
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    logo = models.ImageField(upload_to="logos/", blank=True)
    # School admin ne aarzi password diya hai: teacher ko password badalne ki hidayat dikhti hai (T13)
    must_change_password = models.BooleanField(default=False)

    def __str__(self):
        return self.institute_name or str(self.user)


class TeacherPushToken(models.Model):
    """Teacher app ke phone ka FCM token (Phase T11). Ek user ke kai phones ho sakte hain.
    Token unique hai: wahi phone doosre user se login ho to token naye user ko mil jata hai."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_tokens")
    token = models.CharField(max_length=512, unique=True)
    device = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return f"{self.user_id}: ...{self.token[-6:]}"


class Plan(models.Model):
    """Subscription plan (Free, Basic, Pro...). Had ki value 0 ka matlab bila had (jobs_per_day mein khali = settings ki default)."""
    code = models.SlugField(max_length=30, unique=True)
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=200, blank=True)
    price = models.PositiveIntegerField("Qeemat (PKR)", default=0)
    period_days = models.PositiveIntegerField("Muddat (din)", default=30)
    jobs_per_day = models.PositiveIntegerField(
        "Roz ki generation requests (har user)", null=True, blank=True,
        help_text="Khali = settings.MAX_JOBS_PER_DAY; 0 = bila had")
    questions_per_month = models.PositiveIntegerField("Mahine ke AI sawal (poore school ke)", default=0,
                                                      help_text="0 = bila had")
    max_teachers = models.PositiveIntegerField("Zyada se zyada teachers", default=0, help_text="0 = bila had")
    max_books = models.PositiveIntegerField("Zyada se zyada books", default=0, help_text="0 = bila had")
    is_default = models.BooleanField("Free/default plan", default=False,
                                     help_text="Jis school ki koi chalti subscription na ho use yeh plan milta hai")
    is_active = models.BooleanField("Dikhaya jaye", default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "price", "id"]

    def __str__(self):
        return self.name

    @property
    def is_free(self):
        return self.price == 0


class Subscription(models.Model):
    """School ki plan subscription. Ek waqt mein ek chalti (active aur muddat baqi) subscription maani jati hai."""
    ACTIVE, EXPIRED, CANCELLED = "active", "expired", "cancelled"
    STATUS = [(ACTIVE, "Active"), (EXPIRED, "Expired"), (CANCELLED, "Cancelled")]
    SRC_ADMIN, SRC_PAYMENT, SRC_TRIAL, SRC_REFERRAL = "admin", "payment", "trial", "referral"
    SOURCES = [(SRC_ADMIN, "Admin ne lagaya"), (SRC_PAYMENT, "Payment"), (SRC_TRIAL, "Trial"),
               (SRC_REFERRAL, "Referral reward")]
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="subscriptions")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(max_length=10, choices=STATUS, default=ACTIVE)
    source = models.CharField(max_length=10, choices=SOURCES, default=SRC_ADMIN)
    starts = models.DateTimeField(default=timezone.now)
    expires = models.DateTimeField(null=True, blank=True, help_text="Khali = kabhi khatam nahi")
    note = models.CharField(max_length=200, blank=True)
    amount_pkr = models.PositiveIntegerField("Wasool rakam (PKR)", default=0,
                                             help_text="Is subscription par asal mein kitni rakam mili (trial = 0). Revenue isi se banta hai.")
    # Yaad dehani (Step 21): "reminder_sent" flag. Yahan wo expires likha jata hai jis ke liye yaad dehani ja chuki;
    # muddat barh jaye (renew/referral) to expires badal jata hai aur agli baar nayi yaad dehani jati hai.
    reminder_sent_for = models.DateTimeField(null=True, blank=True, editable=False)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts", "-id"]

    def __str__(self):
        return f"{self.school} - {self.plan} ({self.status})"

    @property
    def is_current(self):
        now = timezone.now()
        return self.status == self.ACTIVE and self.starts <= now and (self.expires is None or self.expires > now)


class Referral(models.Model):
    """Ek school ne doosre naye school ko bulaya (Step 20). Naya school pehli (asal) payment kare to
    bulane wale school ko 1 mahina free milta hai. Ek naya school sirf ek hi referral se juda ho sakta hai."""
    PENDING, REWARDED, SKIPPED = "pending", "rewarded", "skipped"
    STATUS = [(PENDING, "Payment ka intezar"), (REWARDED, "Reward mil gaya"), (SKIPPED, "Reward nahi diya gaya")]
    referrer = models.ForeignKey(School, on_delete=models.CASCADE, related_name="referrals_made")
    referred = models.OneToOneField(School, on_delete=models.CASCADE, related_name="referral_received")
    code = models.CharField(max_length=12)
    status = models.CharField(max_length=10, choices=STATUS, default=PENDING, db_index=True)
    reward_days = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=200, blank=True)
    signup_ip = models.GenericIPAddressField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    rewarded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created", "-id"]

    def __str__(self):
        return f"{self.referrer} -> {self.referred} ({self.status})"


class Notification(models.Model):
    """App ke andar school admin ko dikhne wala paigham (Step 21: plan khatam hone ki yaad dehani)."""
    PLAN_EXPIRY = "plan_expiry"
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, default=PLAN_EXPIRY, db_index=True)
    title = models.CharField(max_length=120)
    body = models.CharField(max_length=300, blank=True)
    url = models.CharField(max_length=200, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created", "-id"]

    def __str__(self):
        return f"{self.school}: {self.title}"


class AIUsage(models.Model):
    """AI ki har kamyab call ka hisaab: kis school/user/job ne kitne token aur kitna kharcha (Step 31).
    Kharcha call ke waqt ki qeemat se likha jata hai, is liye baad mein qeemat badalne se purana hisaab nahi badalta."""
    GENERATE, REGENERATE = "generate", "regenerate"
    KINDS = [(GENERATE, "Generate"), (REGENERATE, "Regenerate")]
    school = models.ForeignKey(School, null=True, blank=True, on_delete=models.CASCADE, related_name="ai_usage")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="+")
    job = models.ForeignKey(GenerationJob, null=True, blank=True, on_delete=models.SET_NULL, related_name="ai_usage")
    kind = models.CharField(max_length=10, choices=KINDS, default=GENERATE)
    provider = models.CharField(max_length=12)
    model = models.CharField(max_length=80, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created", "-id"]
        indexes = [models.Index(fields=["school", "created"], name="quiz_aiusage_school_created")]

    def __str__(self):
        return f"{self.provider} {self.input_tokens}+{self.output_tokens} tokens"

    @property
    def total_tokens(self):
        return self.input_tokens + self.output_tokens


class PaperTemplate(models.Model):
    """School ka apna paper template (board/school ke hisaab se header, section names, hissay)."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="paper_templates")
    name = models.CharField("Template ka naam", max_length=80)
    heading = models.CharField("Header line (board / session)", max_length=150, blank=True)
    mcq_title = models.CharField("MCQ section ka naam", max_length=60, blank=True)
    short_title = models.CharField("Short section ka naam", max_length=60, blank=True)
    long_title = models.CharField("Long section ka naam", max_length=60, blank=True)
    instructions = models.TextField("Default instructions", blank=True)
    show_student_box = models.BooleanField("Name / Roll No", default=True)
    show_marks_table = models.BooleanField("Marks table", default=True)
    show_signatures = models.BooleanField("Signatures", default=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class SchoolPreset(models.Model):
    """School ka apna preset (tadad aur number); Sawal banao form par "Jaldi chunein" mein dikhta hai."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="presets")
    name = models.CharField(max_length=40)
    n_mcq = models.PositiveSmallIntegerField(default=0)
    marks_mcq = models.PositiveSmallIntegerField(default=1)
    n_short = models.PositiveSmallIntegerField(default=0)
    marks_short = models.PositiveSmallIntegerField(default=3)
    n_long = models.PositiveSmallIntegerField(default=0)
    marks_long = models.PositiveSmallIntegerField(default=5)

    class Meta:
        ordering = ["name", "pk"]
        constraints = [models.UniqueConstraint(fields=["school", "name"], name="uniq_preset_name_per_school")]

    def __str__(self):
        return self.name
