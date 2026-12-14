# Scan books: pages ka server (Book Library Step 5)

Scan book = draft banao -> pages ek ek karke upload -> finish. Har image server par Pillow se jaanchi jati hai
aur WebP (quality 75, lambi side <= 2000 px, EXIF rotation seedhi) mein save hoti hai. Asli kaam `quiz/scans.py`
(aur image ka hissa `quiz/scanimg.py`) mein hai; web aur teacher app ek hi code chalate hain.

## Settings (.env se badal sakte hain)
| Naam | Default | Matlab |
|---|---|---|
| SCAN_MAX_PAGE_MB | 10 | ek page ki upload ki had |
| SCAN_MAX_PAGES | 400 | ek book mein zyada se zyada pages |
| SCAN_MAX_SIDE | 2000 | lambi side (pixels) |
| SCAN_WEBP_QUALITY | 75 | WebP quality |

nginx ke peeche `client_max_body_size 12m;` (ya zyada) zaroor rakhein, warna 10 MB ka page 413 par ruk jayega.

## Endpoints
Web (session login + CSRF token) aur app (header `Authorization: Bearer TOKEN`) ka shape ek jaisa hai;
sirf prefix badalta hai: web `/books/...`, app `/api/teacher/books/...`. Jawab JSON: `{ok: true, ...}` ya `{ok: false, error, code}`.

| Kaam | Method + path | Body |
|---|---|---|
| Meri adhoori scan books | GET `books/scan/` | |
| Nayi draft scan book | POST `books/scan/` | title, subject (id) ya subject_name, class_name, board, scope (optional) |
| Pages ki list | GET `books/<id>/pages/` | |
| Ek page upload | POST `books/<id>/pages/` | multipart: `image`, optional `number` (agla number) |
| Page badlo (dobara photo / rotate) | POST `books/<id>/pages/<n>/` | multipart: `image` |
| Page delete | DELETE `books/<id>/pages/<n>/` | |
| Tarteeb badlo | POST `books/<id>/pages/reorder/` | JSON `{"order": [3,1,2]}` (maujooda numbers) |
| Book finish | POST `books/<id>/finish/` | |
| Page ki image (WebP) | GET `books/<id>/pages/<n>/image/` | login/token zaroori, ETag support |

- `number` bhejne par page tabhi banta hai jab wohi agla number ho; warna 409 `page_exists` + `next_number`
  (internet tootne ke baad retry mein duplicate page nahi banta; Step 6/9 isi se "sirf baqi pages" bhejenge).
- Page numbers hamesha 1..N rehte hain (delete ke baad bhi).
- Draft book list mein nazar nahi aati, sirf owner ko (global draft: platform admin ko). Finish ke baad list mein aati hai.
- Chapters ya sawal ban jane ke baad pages ki tadad/tarteeb nahi badal sakti (409 `locked`); page badalna (dobara photo) phir bhi ho sakta hai.
- Access: dekhna `access.books_for`, badalna `access.can_manage_book` (global: platform admin; school: school admin; personal: owner teacher ya school admin).
- Errors: 400 `bad_image` / `bad_format` / `too_small`, 413 `too_large`, 409 `too_many_pages` / `page_exists` / `locked` / `no_pages`, 403 `forbidden` / `plan_limit`, 404 `not_found`, 429 rate limit (app: `scan_page`, `scan_book`).

## Abhi baqi (agle steps)
- AI ka scan pages parhna: Step 7 mein ho gaya (neeche). Camera wali screens: web Step 6, app Step 9. Aakhri jaanch: Step 10 (neeche).

## Web par scan (Step 6): `/books/scan/new/`
- Kitabein page par "📷 Scan se upload" (teacher: Meri Books, school admin: School book). Global Library page par "📷 Scan se global kitab" (sirf platform admin).
- Adhoori books `?book=<id>` se jaari hoti hain ("Meri adhoori scan books" card). Server par ban chuke pages wahan dobara load hote hain.
- Camera (`capture=environment`) ya gallery (kai pages ek saath). Har image browser mein 2000 px tak chhoti hoti hai (WebP, na ho to JPEG); server phir WebP quality 75 banata hai.
- Har page: ↻ ghumayein, ✂ crop (slider), 📷 dobara lein, ◀ ▶ tarteeb, 🗑 hatayein.
- Upload ek ek page, `number` ke saath. Internet tootay to 3 koshish (1s, 3s, 8s), phir ruk jata hai; "Dobara bhejein" sirf baqi pages bhejta hai, internet wapas aane par khud bhi chalta hai.
- Abhi upload na hue pages browser (IndexedDB) mein mehfooz rehte hain; tab band ho jaye to wapas aane par mil jate hain.
- Test (browser ke baghair): `node scripts/test_scan_core.js`


## Step 7: AI scan pages parhta hai
- Sawal banana, chapters dhoondna, ek sawal dobara banana aur Quick Paper: PDF aur scan dono par ek jaisa chalta hai
  (quiz/services.py `_open_source`). Scan book mein har chunk ke pages `image/webp` ke taur par jate hain:
  Gemini ko `inlineData`, Anthropic ko `image` block. Har image se pehle "[Book page N]" likha hota hai.
- Ek request mein pages ki tadad `PAGES_PER_CHUNK` (default 5). Images ka kul size `SCAN_AI_MAX_MB` (default 6) se
  bara ho to images chhoti kar di jati hain.
- Dhundla page: kaam shuru hone se pehle chune hue sab pages jaanche jate hain (`SCAN_BLUR_MIN`, default 300; 0 = band).
  Dhundla page ho to job `failed` hoti hai aur paigham mein page number hote hain; AI ka kharcha nahi hota.
  Khali page ghalti nahi. Threshold nakli pages par naapa gaya hai; asli phone photos dekh kar badalna pad sakta hai.
- Scan mein sawal ka 'evidence' matn se nahi milaya ja sakta (matn nahi hota); is liye teacher review zaroori hai.
- Web: `books/<id>/viewer/?pages=3-7` sawal ke pages asal image se milane ke liye (review mein "pages 3-7" link hai).

## Step 10: aakhri jaanch (security, limits, safai, backup)
- **Rate limit**: web aur app ek hi hisaab share karte hain (`quiz/throttle.py`, cache key `tapi-rate:<scope>:<user id>`).
  Naya page upload/badalna `scan_page` (default 1500/ghanta), nayi draft `scan_book` (30/ghanta), PDF upload `upload`
  (20/ghanta; teacher ki Books page aur platform admin ki Global Library dono). Paar hone par 429 (JSON `code: rate_limited`,
  `retry_after`; PDF form par laal paigham). Badalne ke liye `.env`/settings mein
  `TEACHER_RATE_LIMITS = {"scan_page": (3000, 3600)}`; `(0, x)` = bila had. Delete, reorder aur GET gine nahi jate.
- **Delete par images**: book ya page ki row kisi bhi tareeqe se mite (web, app, Django admin, user ka cascade) to file bhi
  mitti hai (`quiz/signals.py`, transaction commit ke baad; rollback ho to file bachi rehti hai).
- **Safai**: `python manage.py cleanup_scan_drafts [--dry-run] [--days N] [--orphan-hours N]`
  - draft scan book jis par `SCAN_DRAFT_DAYS` (default 14) din se koi page/kaam nahi: book + images hat jati hain
    (aakhri page ki file ka waqt dekha jata hai, sirf banne ka waqt nahi). Ready aur PDF books ko haath nahi lagta.
  - `media/book_pages` mein bina database row ki file jo `SCAN_ORPHAN_HOURS` (default 24) se purani ho, aur khali folder.
  - Deploy workflow har run par chalata hai. Pehli dafa `--dry-run` se dekh lein.
- **Jaanch**: `python manage.py check_scan_media` batata hai ke kaun si page image gum hai ya kis ready book ka
  `page_count` pages se alag hai (gum ho to exit code 1). Deploy mein restore ke baad chalta hai (sirf warning).
- **Backup**: `scripts/snapshot.sh` poora `media/` (scan pages `media/book_pages` samet) tar karta hai, pages ki ginti aur
  size dikhata hai, aur agar tar mein scan pages poore na hon to upload nahi karta. Media 1500 MB se bara ho to warning
  (GitHub Release file ki had 2 GB hai). `scripts/restore.sh` restore ke baad scan pages ki ginti likhta hai.
- Test: `python manage.py test quiz.tests_step10` (URL access matrix, rate limit, safai, signals, 3 logins ka flow).
