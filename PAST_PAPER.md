# Past paper upload (purane paper se sawal)

Teacher app: Sawalon ka bank > search ke saath wala scanner icon. Purane paper ki PDF (12 pages tak) ya photo chunein.
AI sawal aur paper ka pattern nikalta hai. Sawal bank mein **manzoor nahi** (review baqi) jate hain; school admin
"pattern ko preset bana do" chun sakta hai (SchoolPreset: tadad, marks; "attempt any N of M" mein N gina jata hai).

API: `POST /api/teacher/past-paper/` (multipart): `file`, `subject` (id), `dry_run=1` (sirf dikhao, default), `skip_duplicates=1`,
`make_preset=1` (sirf admin), `preset_name`. Jawab: `{total, imported, duplicates, pattern, preset, questions, preset_id}`.
Ghaltiyan: 400 `no_file` / `bad_file` / `too_many_pages` / `no_subject`, 413 `too_large`, 502 `ai_error`, 429 rate limit.

Settings: `PASTPAPER_MAX_MB` (default 8), rate limit scope `pastpaper` (20 / ghanta). nginx mein `client_max_body_size 12m;`.
Code: `quiz/pastpaper.py`. Tests: `python manage.py test quiz.tests_pastpaper`.
Dhyan: kisi board ka copyright wala paper sirf apne istemal ke liye daalein.
