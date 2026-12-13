# Question bank: Excel / CSV import aur export

**Web:** Questions page par "Import (Excel/CSV)", "Export Excel" aur "CSV" buttons. Export page ke filters (subject, type, search) ke mutabiq hota hai.

**Import ke qadam:** Sample file download karein, sawal likhein, "Sirf jaanch" chalayein (kuch save nahi hota), phir "Import karein".

**Columns:** Subject, Type, Question, Option A-D, Correct, Answer / Key points, Marks, Difficulty. Sirf Question zaroori hai
(MCQ ke liye Option A, B aur Correct bhi). Marks khali ho to MCQ=1, Short=2, Long=5. Difficulty khali ho to Medium.

**Hifazat:** Ek file mein 2000 sawal, 5 MB (`MAX_IMPORT_MB`). Excel mein `=`, `+`, `-`, `@` se shuru hone wala text export mein
`'` ke saath likha jata hai taake formula na chale; import par woh `'` wapas hat jata hai. Sirf apne school ke subjects mein import hota hai.

**API (teacher app ke liye):**
- `GET  /api/teacher/questions/export/?format=xlsx|csv&subject=&type=&level=&approved=&mine=1&q=`
- `GET  /api/teacher/questions/import/template/?format=xlsx|csv`
- `POST /api/teacher/questions/import/` (multipart): `file`, `subject` (id, optional), `dry_run=1`, `approved=1`, `skip_duplicates=1`
  Jawab: `{total, valid, imported, duplicates, skipped_duplicates, errors: [{row, message}], errors_total, dry_run}`
