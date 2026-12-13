# Test Maker (Django)

School ya teacher apni kitab (PDF) upload karta hai, AI sirf kitab se sawal banata hai, teacher review/approve karta hai, phir paper print ya PDF hota hai. Student kagaz par test deta hai aur marking teacher khud karta hai. AI marking nahi karta.

A teacher uploads a book PDF, the AI writes exam questions only from the book, the teacher reviews and approves them, builds a paper and prints it (HTML or PDF). Students answer on paper; the teacher marks by hand. The AI never marks anything.

## Setup
    pip install -r requirements.txt
    python manage.py makemigrations quiz
    python manage.py migrate
    python manage.py runserver

Phir http://127.0.0.1:8000/signup/ par teacher account banayein.

## .env (apni keys yahan likhein, kisi ke saath share na karein)
    GEMINI_API_KEY=your_key_here
    # Claude use karna ho:  AI_PROVIDER=anthropic  +  ANTHROPIC_API_KEY=...   (pip install anthropic)
    # AI_CALL_DELAY=2        # 429/quota error aaye to 5 karein
    # PAGES_PER_CHUNK=5      # ek AI call mein kitne pages
    # ONLINE_TESTS_ENABLED=1 # student online test wapas on karna ho (default band)

## Asli workflow (Workflow)
1. **Subject + Upload book**: Pehle ek Subject banayein, phir Books mein PDF upload karein.
2. **Check chapters**: Book page par Chapters kholein. Auto-detect karein (bookmarks ya fehrist se) ya khud likhein/theek karein.
3. **Generate questions**: Kitne MCQ, Short, Long aur har ek ke number dein. Scope chunein: poori kitab, pehla/doosra aadha, ya chunay hue chapters. Progress bar chalta hai; tab band karne par bhi kaam jari rehta hai.
4. **Review**: Har sawal dekhein, edit karein, ghalat ho to hatayein ya "naya sawal banao", phir Approve karein. Bina dekhe "Approve all" na karein.
5. **Make paper and print**: "Paper banayein" se paper banta hai. Paper edit page par sawal hatayein, badlein (Swap) ya upar neeche karein. Phir Print ya PDF, Answer key aur Award list (marks sheet).

Sirf approved sawal papers mein aate hain.

## School aur teachers (Step 9)
- Har user ek **School** ka member hai. Naya signup apna school banata hai aur uska **school admin** hota hai. Purane users ke liye `migrate` ke baad har ek ka apna School khud ban jata hai (naam, address, phone, logo purani profile se copy hote hain; kuch khota nahi).
- **School admin**: book upload/delete, chapters badalna, subject delete, **Teachers** page (username + aarzi password se teacher banana, deactivate/activate), school ki maloomat (naam, logo...) badalna, aur school ke sab papers/jobs dekhna.
- **Teacher**: school ki shared book library aur subjects istemal karta hai, sawal banata hai, paper banata aur print karta hai. Usay sirf apne papers aur jobs nazar aate hain. Question bank poore school mein shared hai (dekhna aur paper mein lagana), lekin edit/delete sirf apne sawal.
- Ek school ka koi user doosre school ka data URL badal kar bhi nahi khol sakta (404).

## Printing
- Teen sections: A (MCQ), B (Short), C (Long), jaise `Q.1 Choose the correct option. (10 x 1 = 10)`.
- Answer key: MCQ jawab + short/long ke model answer / key points.
- Award list: Roll No, Name, Section A/B/C, Total ke saath khali rows.
- Print lines: `SHORT_LINES_PER_MARK`, `LONG_LINES_PER_MARK`, `AWARD_LIST_ROWS` (settings/.env).
- PDF ke liye `pip install reportlab`. Urdu PDF ke liye `pip install arabic-reshaper python-bidi` aur Urdu .ttf font `fonts/` folder mein (ya `PDF_URDU_FONT=path`). Font na ho to "Print paper" wala HTML page use karein.

## Online test (band hai)
Student online test is workflow ka hissa nahi, isliye default mein band hai: student links (`/t/...`, `/a/...`) 404 dete hain aur online test ke buttons, Results card aur online stats nazar nahi aate. Code aur data delete nahi hua. Dobara on karne ke liye `.env` mein `ONLINE_TESTS_ENABLED=1` likhein aur server restart karein.

## Hifazat (Security)
- `SECRET_KEY` khud ban kar `.secret_key` file mein mehfooz hoti hai (ya `.env` mein `SECRET_KEY=`). `DEBUG` default band hai, `ALLOWED_HOSTS` default sirf localhost. Apne computer/phone par `.env` mein `DEBUG=1` likhein; phone/LAN se kholne ke liye `ALLOWED_HOSTS=localhost,127.0.0.1,<apna IP>`.
- `DEBUG` band hone par admin ka CSS nahi aata (normal hai); admin ki zaroorat ho to development mein `DEBUG=1` rakhein.
- HTTPS server par `.env` mein `USE_HTTPS=1` (aur proxy ke peeche ho to `BEHIND_PROXY=1`). Check: `python manage.py check --deploy`.
- Kitab ki PDF sirf login kiye hue us school ke user ko milti hai (`/books/<id>/file/`); `/media/books/...` ab nahi khulta. Logo bhi isi tarah protected hai.
- PDF upload: asli PDF, 50 MB tak (`MAX_UPLOAD_PDF_MB`), password-protected PDF reject.
- Har user roz `MAX_JOBS_PER_DAY` (default 20) generation requests bana sakta hai; baqi ginti generate page par dikhti hai.
- API keys logs aur error messages se saaf kar di jati hain. `.env` ko kabhi zip, chat ya GitHub par na bhejein.

## Poora test (jab sab theek ho)
1. Asli kitab (chapters wali) upload karein; chapters auto-detect ya khud theek karein.
2. Chapter 2 se 10 MCQ (1 number), 5 short (3 number), 2 long (5 number): kul 35 number, tadad bilkul sahi.
3. 2 chapters, phir aadhi kitab, phir poori kitab: progress bar chale, timeout na ho.
4. Review: ek sawal edit, ek hata kar naya banwayein, phir approve.
5. Paper banayein, ek sawal swap karein, print aur PDF dono dekhein; answer key aur award list bhi.
6. Urdu kitab se chhota paper banayein aur print jaanchein.
7. Internet band ya galat API key: saaf error aaye.
8. Dusre school ke account se pehle school ka data na khule.

## Maloom hadood (Known limits)
- Background kaam ek hi server process mein thread se chalta hai (Celery/Redis nahi). Server restart par chalta hua job "failed" dikhega; Retry dabayein.
- Scanned/Urdu kitab mein pages seedha AI ko jate hain: dheera aur mehnga; chapters aksar khud likhne parte hain.
- Free AI plan par poori kitab dheere chalti hai (`AI_CALL_DELAY` barhayein).
- Online student test band hai (`ONLINE_TESTS_ENABLED=1` se on hota hai).

## Tests
    python manage.py test


## Urdu font / Urdu font
- `webfonts/JameelNooriNastaleeq.ttf`: Jameel Noori Nastaleeq. Print/HTML pages (paper, answer key, award list) mein Urdu text isi font mein dikhta hai (sirf Urdu huroof, English wohi rehti hai).
- Urdu paper ka PDF banane ke liye "Print paper" page kholein aur browser se Print > Save as PDF karein. ReportLab wala PDF Nastaleeq ke saath nahi chalta (font mein shaping GSUB se hoti hai), is liye is font ko `fonts/` folder mein na rakhein.

## Teacher Android app API (Phase T1)

- `POST /api/teacher/register/` (username, password, school_name), `POST /api/teacher/login/` (username, password): jawab mein `token` aur `me`.
- `GET /api/teacher/me/`, `POST /api/teacher/logout/`, `GET /api/teacher/logo/`: header `Authorization: Bearer TOKEN`.
- Token 30 din chalta hai; password badalte hi purane token band. 5 galat koshish par 15 minute ka lock (cache `.cache/` folder mein, `.gitignore` mein hai).
- Galti par jawab hamesha `{"ok": false, "error": "..."}`. Code: `quiz/views_api.py`, tests: `python manage.py test quiz.tests_api_auth`.

### Teacher API: library (Phase T2)

- `GET /api/teacher/dashboard/`: books, chapters, questions, approved, pending, papers (web dashboard ke barabar), `running_jobs`, `jobs_left`.
- `GET/POST /api/teacher/subjects/`, `DELETE /api/teacher/subjects/<id>/` (delete sirf school admin).
- `GET /api/teacher/books/?subject=&q=&page=`, `POST /api/teacher/books/` (multipart: subject, title, file; sirf admin), `GET/DELETE /api/teacher/books/<id>/`, `GET /api/teacher/books/<id>/file/` (Range support).
- Tests: `python manage.py test quiz.tests_api_library`.

### Teacher API: chapters (Phase T5)

- `GET /api/teacher/books/<id>/chapters/` (school ka har member), `POST` add (sirf admin; web ke `_read_chapter_post` ke wahi rules).
- `PUT/DELETE /api/teacher/books/<id>/chapters/<cid>/` (sirf admin). Har badlao ke baad chapters dobara number hote hain.
- `POST .../chapters/detect/` {first_page}: auto-detect ka PREVIEW, kuch save nahi hota (AI ko fehrist parhni pare to 1 minute tak lag sakta hai).
- `POST .../chapters/replace/` {chapters:[{title,start_page,end_page}]}: preview/khud theek ki hui list se SAB chapters badalta hai (web ke detect jaisa; purane chapters ke sawal rehte hain, un ka chapter khali ho jata hai).
- Tests: `python manage.py test quiz.tests_api_chapters`.

### Teacher API: sawal generate aur jobs (Phase T6-A)

- `POST /api/teacher/books/<id>/generate/` (JSON): `n_mcq, marks_mcq, n_short, marks_short, n_long, marks_long, language (same|urdu|english), difficulty (mixed|easy|medium|hard), scope (whole|first_half|second_half|selected|pages), chapters:[ids], page_from, page_to`. `GenerateForm` ke wahi rules; job ban kar foran shuru hoti hai. Roz ki had par 429 (`code: daily_limit`). Wahi request 60 second mein dobara aaye to wahi job wapas aati hai (`duplicate: true`).
- `GET /api/teacher/jobs/?book=&active=1&status=&page=` (teacher: apni, admin: school ki sab), `GET jobs/<id>/`, `GET jobs/<id>/status/` (progress), `POST jobs/<id>/start/` (start/retry), `POST jobs/<id>/cancel/`.
- AI ke errors job `message` mein Roman Urdu mein aate hain, API key `services._scrub` se hamesha saaf.
- Tests: `python manage.py test quiz.tests_api_jobs` (AI/thread nahi chalta, `start_job` mock hota hai).


## Teacher API: Phase T7 (review)
`GET api/teacher/review/?job=|book=&status=pending|approved|all&type=&chapter=&page=`, `POST review/bulk/` (approve_all / approve_chapter / delete_pending; approve_all aur delete_pending ko `confirm: true` chahiye),
`GET/PUT/DELETE questions/<id>/`, `POST questions/<id>/approve/`, `POST questions/<id>/regenerate/`, `POST books/<id>/approve-all/` (`confirm: true`).
Tests: `python manage.py test quiz.tests_api_review`. Koi migration nahi.

## Teacher API: Phase T8 (question bank)
`GET api/teacher/questions/?subject=&type=&level=E|M|H&approved=1|0&book=&chapter=&q=&mine=1&page=` (school ka sab bank), `POST questions/` (khud sawal; QuestionForm ke rules, number >= 1).
`PUT questions/<id>/` ab `"bank": true` ke sath QuestionForm ke rules par chalta hai (qisam/subject badal sakte hain, MCQ mein A aur B kafi); bina `bank` ke T7 wala review form (4 options zaroori). `POST questions/<id>/approve/` mein `{"approved": false}` se approve wapas.
Edit/delete sirf apna (admin: sab); doosre school ka sab 404. Tests: `python manage.py test quiz.tests_api_bank`. Koi migration nahi.

## Teacher API: Phase T9 (papers)
`GET api/teacher/papers/?q=&subject=&page=`, `POST papers/` (`title, subject, exam_name, class_name, exam_date (YYYY-MM-DD), instructions, duration_minutes` + `question_ids: [...]` ya `random_count`), `POST jobs/<id>/paper/` (job ke sirf approved sawal; `n_pending` wapas aata hai).
`GET/PUT/DELETE papers/<id>/` (jawab mein `sections` A/B/C, `total_marks`, `target_marks`, `differs`), `GET papers/<id>/candidates/?swap=<qid>|type=&chapter=&q=&page=`, `POST papers/<id>/add/ {question_id}`,
`POST papers/<id>/questions/<qid>/swap/ {new_id}` (usi qisam ka), `.../remove/`, `.../move/up|down/`. Har badlav ke jawab mein taaza paper + sections.
Sirf approved sawal, isi subject ke, school ke (web ke paper_pick jaisa). Teacher sirf apne papers, admin sab; doosre school ka sab 404. Online test/shuffle fields API mein nahi.
Tests: `python manage.py test quiz.tests_api_papers`. Koi migration nahi.

## Teacher API: Phase T10 (PDF, key, award list, print link)
`GET api/teacher/papers/<id>/pdf/?key=1` : `pdf.build_paper_pdf` (web jaisa). Urdu paper par (font/shaping na ho) PDF nahi banta, jawab JSON `{needs_print_page: true, print_type}`. Khali paper par 400 `empty_paper`. File ka naam `Paper_title.pdf` / `Paper_title_key.pdf`.
`GET papers/<id>/print-link/?type=paper|key|award&rows=1..100` -> `{url, expires_in: 300}`: signed link (salt `teacher-print-v1`, 5 minute, password badalne/account band hone par bekar). Link kholne par web wala `paper_print` / `award_list` HTML page aata hai (school header + logo bhi isi link se, `.../print/<token>/logo/`); Bearer token URL mein kabhi nahi.
Teacher sirf apne papers, admin sab; doosre school ka 404. Tests: `python manage.py test quiz.tests_api_print`. Koi migration nahi.


## Teacher API: Phase T11 (push token + job alerts, sirf backend)
- `POST api/teacher/push-token/` `{token, device}`: phone ka FCM token save/refresh (naya = 201, refresh = 200). `DELETE` `{token}`: apna token hata do. Wahi phone doosre user se login ho to token naye user ko mil jata hai; har user ke aakhri 10 token rakhe jate hain.
- `POST api/teacher/logout/` mein `{"push_token": "..."}` bheji jaye to sirf us phone ka token hat jata hai (bheje bina bhi logout chalta hai).
- `quiz/teacher_push.py`: FCM HTTP v1 sender. Job khatam hone par (sawal tayyar / failed / cancel) teacher ke sab phones par push jati hai (`services._push`, alag thread, try/except: push fail ho to job kabhi nahi rukti). Channel `kaam_updates`, data mein `type, job_id, book_id, screen=review`. Kharab/purane token (404 UNREGISTERED) khud hat jate hain.
- Secret sirf `.env` mein: `FCM_SERVICE_ACCOUNT_JSON=` (service-account JSON file ka path, ya poora JSON aik line mein). Na ho to push chup-chap band, server theek chalta hai. Packages: `pip install -r requirements.txt` (google-auth, requests).
- Test: `python manage.py test_teacher_push --check` (secret + Google login ki jaanch), phir `python manage.py test_teacher_push USERNAME` (us ke registered phones par push).
- **Migration (additive, naya model TeacherPushToken):** `python manage.py showmigrations quiz` dekhein, phir `python manage.py makemigrations quiz` (khud agla number aur sahi `dependencies` banata hai; sirf `CreateModel TeacherPushToken` hona chahiye), phir `python manage.py migrate`. Nayi migration file repo mein commit karein.
- Tests: `python manage.py test quiz.tests_api_push`.

## Teacher API: Phase T13 (school admin, account)
- `GET api/teacher/teachers/` (sirf admin): school ke members (`id, username, name, role, is_active, is_me, must_change_password`). `POST teachers/ {username, password, first_name}` (web wala `TeacherForm`, 201; teacher ko `must_change_password: true`). `POST teachers/<id>/toggle/`: activate/deactivate (band hone par us ke push token bhi hat jate hain); admin khud ko ya doosre school ke teacher ko nahi (404).
- `GET api/teacher/school/` (sab), `POST school/` (sirf admin; multipart `logo` file ya JSON; `name, address, phone, clear_logo`; jo field na bheji jaye woh waisi rehti hai). `ProfileForm` ke rules: logo PNG/JPG/WebP, 2 MB. `me.school.logo_url` mein ab `?v=` hota hai (logo badle to app cache nahi dikhati).
- `POST api/teacher/profile/ {first_name}`: apna naam.
- `POST api/teacher/password/ {old_password, new_password, new_password2?}`: Django ke password validators; kamyabi par purane SAB token band aur **is device ke liye naya token** jawab mein (`token, me`). Galat purane password par login jaisa lockout (5 koshish, 429). `must_change_password` saaf.
- `POST api/teacher/delete-account/ {password, confirm: true}`: **policy**: (1) akela school admin delete kare to POORA school mit jata hai (users, kitabein + PDF files, sawal, papers, logo). (2) Teacher (ya aisa admin jis ke saath doosra active admin ho) delete kare to sirf zaati maloomat saaf (username -> `deleted-<id>`, naam, email, password, push token), login hamesha ke liye band; school ki kitabein/sawal/papers school ke paas rehte hain (kyunke woh saajhe hain). Chal raha/queued job ho to 409 `active_jobs`. Jawab `deleted: "school" | "account"`.
- **Migration (additive):** `Profile.must_change_password` (BooleanField, default False). `python manage.py makemigrations quiz` aur `python manage.py migrate` (agar T11 ki migration abhi nahi bani to dono model ek hi migration mein aa jayenge). Purane teachers par flag False rehta hai.
- Tests: `python manage.py test quiz.tests_api_account`.

## Teacher API: Phase T14 (app-info)
- `GET /api/teacher/app-info/` (bina token): `app.min_build`, `app.latest_build`, `app.update_url`, `app.update_message`, `support.text/phone/email`. Qeematein settings/.env se: `TEACHER_APP_MIN_BUILD`, `TEACHER_APP_LATEST_BUILD`, `TEACHER_APP_UPDATE_URL`, `TEACHER_APP_UPDATE_MESSAGE`, `TEACHER_SUPPORT_TEXT`, `TEACHER_SUPPORT_PHONE`, `TEACHER_SUPPORT_EMAIL`.
- Koi migration nahi. Tests: `python manage.py test quiz.tests_api_appinfo`.

## Teacher API: Phase T15 (rate limit, gzip, deploy)
- Rate limit: login (IP), register, upload, generate, regenerate, password par 429 (`code: rate_limited`). Badalne ke liye settings mein `TEACHER_RATE_LIMITS = {"generate": (20, 3600)}`. Cache FileBased hai (kai workers ek ginti dekhte hain).
- gzip: `quiz.middleware.TeacherApiGzipMiddleware` (sirf /api/teacher/ ke JSON).
- Deploy check: `.env` mein `DEBUG=0`, `USE_HTTPS=1`, `BEHIND_PROXY=1` (nginx ke peeche), phir `python manage.py check --deploy`.
- nginx: `client_max_body_size 60m;` aur `proxy_read_timeout 120s;` (50 MB PDF + PDF banane ke liye); gunicorn `--timeout 120`.
- Tests: `python manage.py test quiz.tests_api_release`, aur poora `python manage.py test`.
- Known limit: AI kaam server process ke thread mein chalta hai (restart par job "failed", Retry se dobara). Bohat teachers hon to Celery/Redis aur PostgreSQL ka mashwara.
