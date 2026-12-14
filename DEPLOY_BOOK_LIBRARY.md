# Book Library + Scan: deploy ke steps (Step 10)

## Server par lagane se pehle
1. **Backup lein**: database (`mysqldump`) aur `media/` folder (is mein `media/books` PDFs aur `media/book_pages` scan pages hain).
   GitHub Actions wale deploy mein `Aakhri backup` step yeh khud karta hai; haath se: `bash scripts/snapshot.sh`.
2. Naya code lagayein. Is release mein naya migration **nahi** hai (migrations Step 1/5 ke hain; agar pehle nahi chali to chalegi).
3. `pip install -r requirements.txt` (Pillow zaroori hai).
4. `python manage.py migrate --noinput`
5. `python manage.py check_scan_media` (gum images ki jaanch) aur `python manage.py cleanup_scan_drafts --dry-run` (dekhein kya hatega),
   phir `python manage.py cleanup_scan_drafts`.

## Settings (.env)
| Naam | Default | Matlab |
|---|---|---|
| SCAN_MAX_PAGE_MB | 10 | ek page ki upload ki had |
| SCAN_MAX_PAGES | 400 | ek book ke pages |
| SCAN_MAX_SIDE / SCAN_WEBP_QUALITY | 2000 / 75 | image ka size aur quality |
| PAGES_PER_CHUNK / SCAN_AI_MAX_MB | 5 / 6 | AI ki ek request ka size |
| SCAN_BLUR_MIN | 300 | dhundle page ki jaanch (0 = band) |
| SCAN_DRAFT_DAYS | 14 | adhoori draft kitne din baad hatay |
| SCAN_ORPHAN_HOURS | 24 | bina rishte ki image kitni purani ho to hatay |

## Web server (nginx / tunnel)
- `client_max_body_size 12m;` (ya zyada): 10 MB ka page 413 par na ruke. PDF upload 50 MB hai, us ke liye us URL par 55m.
- `/media/` ko public serve **na** karein: scan pages sirf login ke baad `books/<id>/pages/<n>/image/` se milte hain.
  (Cloudflare tunnel wale setup mein `/media/` Django ke zariye nahi khulta; nginx par `location /media/ { deny all; }` rakhein.)
- Cache: rate limit cache mein hai. Ek se zyada gunicorn process hon to shared cache (Redis/file) rakhein; abhi file cache hai.

## Deploy ke baad jaanch (3 logins)
1. Platform admin: Global Library -> "Scan se global kitab" -> 2 pages -> Finish. Har school mein dikhe.
2. School admin: School book scan karke upload; teacher ki personal book dikhe.
3. Teacher: Meri Books mein scan/PDF upload; doosre teacher ko na dikhe; global/school book par edit/delete na ho.
4. App (Android): upload, list, sawal banana, delete.

## Waapsi (rollback)
Purana code wapas lagayein aur backup se `media/` + database restore karein (`scripts/restore.sh`). Migrations sirf cheezein add karti hain.

## Rozana nigrani
- GitHub Actions log mein `Media: N MB, scan pages: N` (har backup par). 1500 MB par warning aati hai.
- `python manage.py cleanup_scan_drafts` har deploy par chalta hai.
