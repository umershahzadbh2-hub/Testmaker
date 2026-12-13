# Admin dashboard (Step 32)

Sirf **staff** (superuser ya `is_staff`) ke liye: `/ops/` (nav mein "📈 Admin"). Doosre users ko 403.
`ensure_admin` ka banaya hua admin (ADMIN_USERNAME) superuser hota hai, is liye usay nav mein yeh link nazar aata hai.

## Kya dikhta hai
- **Users:** kul users, active accounts, schools, admins/teachers, naye users (mahina / 7 din), active users (pichle 30 din mein job ya paper banaya).
- **Istemal (is mahine):** generation jobs (done/failed), AI se bane sawal, papers, AI calls/tokens/kharcha, aur kharche ke hisaab se top 10 schools.
- **Revenue:** is mahine ki wasooli, MRR (andaza), kul wasooli, bachat (wasooli - AI kharcha), pichle 6 mahine, schools plan ke hisaab se, aur 7 din mein khatam hone wali subscriptions.

## Revenue kahan se aata hai
`Subscription.amount_pkr` ("Wasool rakam") se. `billing.assign_plan()` plan ki qeemat likhta hai (trial mein 0).
Django admin mein naya Subscription banate waqt rakam khali chhodein to plan ki qeemat khud likh di jati hai; kam/zyada wasool hui ho to khud likh dein.
Step 30 (online payment) aane par payment kamyab hote hi isi tarah subscription banegi, aur dashboard khud sahi ho jayega.

MRR = abhi chalti paid plans ki qeemat, 30 din ke hisaab se barabar. (Trial wale school bhi plan ki qeemat se ginay jate hain.)

Tests: `python manage.py test quiz.tests_dashboard`
