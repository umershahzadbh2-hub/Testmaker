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


class Book(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    title = models.CharField(max_length=200)
    file = models.FileField(upload_to="books/")
    page_count = models.PositiveIntegerField(default=0)
    uploaded = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded"]

    def __str__(self):
        return self.title

    def chapter_overlap(self, start, end, exclude_pk=None):
        """Koi aisa chapter jis ke pages [start, end] se takrate hon (warna None)."""
        qs = self.chapters.filter(start_page__lte=end, end_page__gte=start)
        if exclude_pk:
            qs = qs.exclude(pk=exclude_pk)
        return qs.first()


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
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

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
