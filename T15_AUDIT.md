# T15 Audit (pehle list, phir fixes)

## Backend
| # | Nateeja | Halat |
|---|---------|-------|
| 1 | Rate limit sirf login lockout par tha | FIX: `_throttle` (register, login IP, upload, generate, regenerate, password). Hadd `TEACHER_RATE_LIMITS` se. Cache kharab ho to kaam nahi rukta. |
| 2 | Bade JSON jawab bina compress | FIX: `quiz/middleware.TeacherApiGzipMiddleware` (sirf /api/teacher/ ka application/json, >1 KB). PDF, kitab ki file (Range), print HTML ko haath nahi. |
| 3 | Logs: API key saaf hoti thi, token/password nahi | FIX: `logfilters` mein Bearer token, print-link token, password/token fields. |
| 4 | N+1 queries | OK dekha: books/jobs/papers annotate, questions/teachers select_related. Koi naya masla nahi mila. |
| 5 | Har endpoint par token + role | OK: sab `teacher_api`/`public_api`; test mein 8 endpoints bina token 401 + `no-store`. |
| 6 | Token expiry, password badalne par purane token | OK (T1/T13), badla nahi. |
| 7 | Upload size/type | OK: BookForm (50 MB, asli PDF, password reject), Django upload limits settings mein. |
| 8 | Server restart par job | OK: `refresh_job_state` saaf message + Retry. |
| 9 | Print-link 5 minute | OK (T10). |
| 10 | `check --deploy` | Aap ke server par chalana hai (neeche README). Settings mein HTTPS/HSTS/secure cookies `USE_HTTPS=1` par. |

## App
| # | Nateeja | Halat |
|---|---------|-------|
| 1 | Global error handler nahi tha | FIX: runZonedGuarded + FlutterError/PlatformDispatcher + friendly ErrorWidget (log mein sirf galti ki qism). |
| 2 | Bade font par layout | FIX: text scale 0.9 se 1.3 tak. |
| 3 | Haptics, page transitions | FIX: tab badalne/approve par halka haptic, Zoom transition. |
| 4 | Splash/icon | FIX: `tool/make_icon.py` (default icon; apni PNG `teacher_app/assets_src/icon.png` rakhein), launch rang neela. |
| 5 | Release signing, AAB | FIX: `build_teacher_release.yml` + `tool/patch_signing.py` (ENV se, debug key kabhi nahi). |
| 6 | Version bump | 1.2.0+3 (pubspec + app_version.dart). |
| 7 | Dark mode | NAHI kiya (plan mein optional). |
| 8 | Final naam / app id | Abhi placeholder (workflow env). Final hone par sirf wahan badlein. |
| 9 | Roman Urdu proof-read, final QA, kam RAM phone | Aap ke haath se (phone par) karna hai. |
