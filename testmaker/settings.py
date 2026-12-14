from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent

# --- .env loader (koi extra package nahi chahiye) ---
import os
_env = BASE_DIR / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8-sig").splitlines():
        _line = _line.strip()
        if not _line or _line.startswith("#") or "=" not in _line:
            continue
        _k, _v = _line.split("=", 1)
        os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))


def _env_bool(name, default=False):
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


def _env_list(name, default):
    raw = os.environ.get(name)
    return [x.strip() for x in raw.split(",") if x.strip()] if raw else list(default)


def _load_secret_key():
    """SECRET_KEY: .env se; na ho to ek dafa random bana kar .secret_key file mein mehfooz (git mein nahi jati)."""
    key = os.environ.get("SECRET_KEY") or os.environ.get("DJANGO_SECRET_KEY")
    if key:
        return key
    import secrets
    f = BASE_DIR / ".secret_key"
    try:
        if f.exists() and len(f.read_text().strip()) >= 50:
            return f.read_text().strip()
        key = secrets.token_urlsafe(64)
        f.write_text(key)
        try:
            f.chmod(0o600)
        except OSError:
            pass
        return key
    except OSError:
        return secrets.token_urlsafe(64)       # file nahi likh sakte: is run ke liye aarzi key


SECRET_KEY = _load_secret_key()
# Mehfooz default: DEBUG band. Apne computer/phone par development ke liye .env mein DEBUG=1 likhein.
DEBUG = _env_bool("DEBUG", False)
# Comma se alag; masalan ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.5  (sab ke liye *, sirf zaroorat par)
ALLOWED_HOSTS = _env_list("ALLOWED_HOSTS", ["localhost", "127.0.0.1", "[::1]"])
CSRF_TRUSTED_ORIGINS = _env_list("CSRF_TRUSTED_ORIGINS", [])
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "quiz",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "quiz.middleware.TeacherApiGzipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "testmaker.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "quiz.context.teacher_profile",
    ]},
}]
WSGI_APPLICATION = "testmaker.wsgi.application"
# --- Database: MySQL ---
# Sab kuch .env se: DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT.
# Driver PyMySQL (pure Python, Termux/Windows par bhi bina compile ke chalta hai); mysqlclient ho to wohi use hoga.
try:
    import pymysql
    pymysql.install_as_MySQLdb()
except ImportError:
    pass            # mysqlclient install ho to theek, warna Django saaf error dega
DATABASES = {"default": {
    "ENGINE": "django.db.backends.mysql",
    "NAME": os.environ.get("DB_NAME", "testmaker"),
    "USER": os.environ.get("DB_USER", "root"),
    "PASSWORD": os.environ.get("DB_PASSWORD", ""),
    "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
    "PORT": os.environ.get("DB_PORT", "3306"),
    "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
    # utf8mb4: Urdu aur emoji sahi save hon
    "OPTIONS": {"charset": "utf8mb4", "init_command": "SET sql_mode='STRICT_TRANS_TABLES'"},
    "TEST": {"CHARSET": "utf8mb4", "COLLATION": "utf8mb4_unicode_ci"},
}}
LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Karachi"
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

import os
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
MAX_UPLOAD_PDF_MB = float(os.environ.get("MAX_UPLOAD_PDF_MB", "50"))        # kitab ki PDF ki had
MAX_IMPORT_MB = float(os.environ.get("MAX_IMPORT_MB", "5"))                # question bank import file ki had
# Referral (Step 20): naya school pehli payment kare to bulane wale ko itne din free (0 = referral reward band)
REFERRAL_REWARD_DAYS = int(os.environ.get("REFERRAL_REWARD_DAYS", "30"))
# Ek school zyada se zyada kitne reward le sakta hai (0 = bila had); galat istemal se bachao
REFERRAL_MAX_REWARDS = int(os.environ.get("REFERRAL_MAX_REWARDS", "12"))
MAX_JOBS_PER_DAY = int(os.environ.get("MAX_JOBS_PER_DAY", "20"))            # har user roz kitne generation jobs (0 = bila had)
DATA_UPLOAD_MAX_MEMORY_SIZE = int((MAX_UPLOAD_PDF_MB + 10) * 1024 * 1024)
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
# Scan books (Book Library Step 5): har page server par WebP banta hai
SCAN_MAX_PAGE_MB = float(os.environ.get("SCAN_MAX_PAGE_MB", "10"))          # ek page ki upload ki had
SCAN_MAX_PAGES = int(os.environ.get("SCAN_MAX_PAGES", "400"))               # ek book mein zyada se zyada pages
SCAN_MAX_SIDE = int(os.environ.get("SCAN_MAX_SIDE", "2000"))                # lambi side (pixels)
SCAN_WEBP_QUALITY = int(os.environ.get("SCAN_WEBP_QUALITY", "75"))
# Step 7: AI ko bhejne se pehle scan pages ki jaanch aur request ka size
SCAN_BLUR_MIN = float(os.environ.get("SCAN_BLUR_MIN", "300"))                # is se kam saaf page dhundla (0 = jaanch band)
SCAN_AI_MAX_MB = float(os.environ.get("SCAN_AI_MAX_MB", "6"))                # ek AI request mein pages ki images ka kul size
# Step 10: adhoori scan draft kitni der baad hategi (din; aakhri page ke baad se), aur bina rishte ki image files kab (ghante)
SCAN_DRAFT_DAYS = int(os.environ.get("SCAN_DRAFT_DAYS", "14"))
SCAN_ORPHAN_HOURS = int(os.environ.get("SCAN_ORPHAN_HOURS", "24"))
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
PDF_URDU_FONT = os.environ.get("PDF_URDU_FONT", "")
# Math/science symbols (Greek, root, arrows) ke liye Unicode font. Khali ho to assets/math/DejaVuSans.ttf istemal hota hai.
PDF_MATH_FONT = os.environ.get("PDF_MATH_FONT", "")
MAX_QUESTIONS_PER_JOB = int(os.environ.get("MAX_QUESTIONS_PER_JOB", "200"))   # ek dafa me kul sawal

# Online student test (/t/... aur /a/...). Default band: teacher paper print karke khud marking karta hai.
# .env mein ONLINE_TESTS_ENABLED=1 likh kar dobara on kar sakte hain.
# Help page par video ka link (.env mein HELP_VIDEO_URL=https://...). Sirf http/https qubool hai.
HELP_VIDEO_URL = os.environ.get("HELP_VIDEO_URL", "").strip()
if not HELP_VIDEO_URL.lower().startswith(("http://", "https://")):
    HELP_VIDEO_URL = ""

ONLINE_TESTS_ENABLED = os.environ.get("ONLINE_TESTS_ENABLED", "0").strip().lower() in ("1", "true", "yes", "on")

PAGES_PER_CHUNK = int(os.environ.get("PAGES_PER_CHUNK", "5"))
AI_CALL_DELAY = float(os.environ.get("AI_CALL_DELAY", "2"))          # do AI calls ke darmiyan sleep (seconds)
AI_MAX_RETRIES = int(os.environ.get("AI_MAX_RETRIES", "3"))          # har call ki koshishen
AI_TOPUP_CALLS = int(os.environ.get("AI_TOPUP_CALLS", "5"))          # kami poori karne ki ziyada se ziyada calls (har chapter, phir baqi chapters se)
JOB_TIMEOUT_MINUTES = int(os.environ.get("JOB_TIMEOUT_MINUTES", "30"))

# --- Background worker (Celery + Redis) ---
# Default band: job purane tareeqe se thread mein chalti hai (kuch install karne ki zaroorat nahi).
# .env mein USE_CELERY=1 likhein, Redis chalayein aur worker shuru karein: scripts/run_worker.sh
USE_CELERY = os.environ.get("USE_CELERY", "0").strip().lower() in ("1", "true", "yes", "on")
CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_WORKER_CONCURRENCY = int(os.environ.get("CELERY_CONCURRENCY", "2"))   # ek waqt mein kitni jobs
CELERY_TASK_IGNORE_RESULT = True              # natija DB mein hai (GenerationJob), result backend nahi chahiye
CELERY_TASK_ACKS_LATE = True                  # worker beech mein mar jaye to job dobara line mein aati hai
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1         # lambi jobs: har worker ek hi job uthaye
CELERY_TASK_TIME_LIMIT = (JOB_TIMEOUT_MINUTES + 5) * 60
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
# Redis mein redelivery ka waqt job ke time-limit se bara hona chahiye, warna chalti job dobara uth jati hai.
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": (JOB_TIMEOUT_MINUTES + 15) * 60}

# --- Teacher app push (Phase T11) ---
# Firebase service-account: .env mein JSON file ka path ya poora JSON (aik line mein). Na ho to push chup-chap band rehti hai.
FCM_SERVICE_ACCOUNT_JSON = os.environ.get("FCM_SERVICE_ACCOUNT_JSON", "").strip()
# Job khatam hone par push alag thread mein jaye (job kabhi nahi rukti). Tests mein False kar dete hain.
TEACHER_PUSH_ASYNC = True

# --- Teacher app rate limit (Phase T15) ---
# {scope: (kitni dafa, kitne second mein)}; (0, x) = bila had. Scopes: login_ip, register, upload, generate, regenerate, password.
# TEACHER_RATE_LIMITS = {"generate": (20, 3600)}   # sirf wahi likhein jo badalna ho

# --- Teacher app info (Phase T14): GET api/teacher/app-info/ ---
# TEACHER_APP_MIN_BUILD: isse purani app par "update karein" screen aati hai (app ke pubspec ka build number, jaise 1.1.0+2 mein 2).
TEACHER_APP_MIN_BUILD = int(os.environ.get("TEACHER_APP_MIN_BUILD", "1"))
TEACHER_APP_LATEST_BUILD = int(os.environ.get("TEACHER_APP_LATEST_BUILD", "1"))
TEACHER_APP_UPDATE_URL = os.environ.get("TEACHER_APP_UPDATE_URL", "")          # APK/Play Store ka link
TEACHER_APP_UPDATE_MESSAGE = os.environ.get("TEACHER_APP_UPDATE_MESSAGE", "")
TEACHER_SUPPORT_TEXT = os.environ.get("TEACHER_SUPPORT_TEXT", "")
TEACHER_SUPPORT_PHONE = os.environ.get("TEACHER_SUPPORT_PHONE", "")
TEACHER_SUPPORT_EMAIL = os.environ.get("TEACHER_SUPPORT_EMAIL", "")

# --- Plan expiry ki yaad dehani (Step 21) ---
# Plan khatam hone se itne din pehle (python manage.py send_expiry_reminders, roz chalta hai). 0 = yaad dehani band.
REMINDER_DAYS = int(os.environ.get("REMINDER_DAYS", "7"))
# Website ka pura address (jaise https://tests.example.com): email mein "Renew" link ke liye (cron mein request nahi hoti)
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
# Email: EMAIL_HOST na ho to email sirf console/log mein likhi jati hai (bheji nahi jati); in-app aur push phir bhi jate hain.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1").strip().lower() in ("1", "true", "yes", "on")
EMAIL_BACKEND = ("django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST
                 else "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL") or EMAIL_HOST_USER or "noreply@localhost"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")     # global/default key (jis school ki apni key na ho)
# Schools ki apni Gemini keys DB mein is key se encrypt hoti hain (na ho to SECRET_KEY use hoti hai). Ek dafa likh kar mehfooz rakhein.
FIELD_ENCRYPTION_KEY = os.environ.get("FIELD_ENCRYPTION_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
# "gemini" ya "anthropic"; default: jiski key set ho
AI_PROVIDER = os.environ.get("AI_PROVIDER") or ("gemini" if GEMINI_API_KEY else "anthropic")

# --- AI kharcha (Step 31) ---
# Qeemat USD per 1 million tokens: (input, output). Yeh andaza hain, apne provider ki asal qeemat .env mein likhein:
#   AI_PRICE_INPUT_PER_M / AI_PRICE_OUTPUT_PER_M (jo provider chal raha ho uske liye), ya GEMINI_PRICE_IN/OUT, ANTHROPIC_PRICE_IN/OUT
def _price(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


AI_PRICES = {
    "gemini": (_price("GEMINI_PRICE_IN", os.environ.get("AI_PRICE_INPUT_PER_M", "0.10")),
               _price("GEMINI_PRICE_OUT", os.environ.get("AI_PRICE_OUTPUT_PER_M", "0.40"))),
    "anthropic": (_price("ANTHROPIC_PRICE_IN", os.environ.get("AI_PRICE_INPUT_PER_M", "3.00")),
                  _price("ANTHROPIC_PRICE_OUT", os.environ.get("AI_PRICE_OUTPUT_PER_M", "15.00"))),
}
USD_TO_PKR = _price("USD_TO_PKR", "280")           # kharcha rupay mein dikhane ke liye

# print / PDF
SHORT_LINES_PER_MARK = float(os.environ.get("SHORT_LINES_PER_MARK", "1"))   # short jawab ki lines = marks x yeh
LONG_LINES_PER_MARK = float(os.environ.get("LONG_LINES_PER_MARK", "2"))     # long jawab ki lines = marks x yeh
AWARD_LIST_ROWS = int(os.environ.get("AWARD_LIST_ROWS", "40"))

# --- hifazat (security) ---
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# HTTPS par chalate waqt .env mein USE_HTTPS=1 likhein (cookies secure, HTTP se HTTPS redirect, HSTS).
# Sirf http://127.0.0.1 par chalana ho to band rakhein, warna login nahi chalega.
if _env_bool("USE_HTTPS", False):
    SECURE_SSL_REDIRECT = _env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = _env_bool("SECURE_HSTS_PRELOAD", False)
    if _env_bool("BEHIND_PROXY", False):      # nginx wagera ke peeche
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Password ki hifazat: kamzor password (jaise "123") qabool nahi hota.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Logs: API keys kabhi bahar na jayen (message aur traceback dono saaf hote hain).
LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "filters": {"redact": {"()": "quiz.logfilters.RedactSecrets"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "filters": ["redact"]}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "WARNING")},
}

# Cache (teacher app ke login lockout ke liye): file par, taake kai gunicorn workers ek hi ginti dekhein.
# (Default LocMemCache har worker ka alag hota hai.) Folder .env mein CACHE_DIR se badal sakte hain.
CACHES = {"default": {
    "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
    "LOCATION": os.environ.get("CACHE_DIR") or str(BASE_DIR / ".cache"),
}}

# `manage.py test` ko tez karne ke liye (asli server par asli hasher hi chalta hai)
import sys
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


# Termux (Android) ke shared storage par fcntl.flock chalta nahi (OSError 38), is liye
# file save karte waqt Django ka file-lock band kar dete hain. Sirf Termux par lagta hai.
if os.environ.get("PREFIX", "").startswith("/data/data/com.termux") or os.environ.get("NO_FILE_LOCKS") == "1":
    from django.core.files import locks as _locks
    _locks.lock = lambda f, flags: True
    _locks.unlock = lambda f: True

# Sawal banane ki request se pehle AI key ki jaanch. Tests mein AI mock hota hai aur key nahi hoti, is liye wahan band.
import sys
AI_KEY_PRECHECK = sys.argv[1:2] != ["test"]
