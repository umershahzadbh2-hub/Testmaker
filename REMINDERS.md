# Plan expiry ki yaad dehani (Step 21): 7 din pehle

## Kaise chalta hai
Roz ek command chalti hai: `python manage.py send_expiry_reminders`. Jis school ka chalta paid/trial plan
`REMINDER_DAYS` (default **7**) din ke andar khatam hone wala ho, us ke school admin(s) ko:
1. **App ke andar**: har page ke upar banner ("Basic plan 7 din mein khatam", **Renew karein** button, "Theek hai" se band).
   Teacher app ke liye `GET api/teacher/notifications/` aur `POST api/teacher/notifications/<id>/read/` (sirf admin).
2. **Email**: school admin ke email par (Renew link ke sath). Email profile page ya signup par likhi jati hai (optional).
3. **Push**: teacher app wale admin ke phone par (FCM pehle se set ho to).
4. WhatsApp abhi nahi (gateway Feature 13 mein lagega).

Free plan par muddat nahi hoti, is liye usay yaad dehani nahi jati.

## Duplicate se bachao ("reminder_sent" flag)
`Subscription.reminder_sent_for` mein wo `expires` likha jata hai jis ki yaad dehani ja chuki. Command din mein kitni
bhi baar chale (ya do ek saath), ek muddat ke liye sirf ek yaad dehani jati hai. Plan renew ho ya referral se barh
jaye to `expires` badal jata hai: banner hat jata hai aur naye expiry ke qareeb dobara yaad dehani aati hai.
Email/push fail ho to baqi channels nahi rukte; in-app notification phir bhi banti hai.

## Settings (.env)
| Naam | Default | Matlab |
|---|---|---|
| `REMINDER_DAYS` | 7 | kitne din pehle (0 = band) |
| `SITE_URL` | khali | website ka pura address, email ke Renew link ke liye |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | khali | SMTP. `EMAIL_HOST` na ho to email sirf console/log mein jati hai, bheji nahi jati |

## Roz chalana
- GitHub Actions wale server par `deploy.yml` mein har start par yeh step chalta hai (duplicate nahi jati).
- Apne server par cron: `0 9 * * * cd /path/to/app && python manage.py send_expiry_reminders`
- Pehle dekhne ke liye: `python manage.py send_expiry_reminders --dry-run` (`--days 10` se din badal sakte hain).

## Files
`quiz/reminders.py`, `quiz/management/commands/send_expiry_reminders.py`, `quiz/models.py` + `migrations/0017_expiry_reminders.py`
(`Notification`, `Subscription.reminder_sent_for`), `templates/base.html` (banner), `quiz/tests_reminders.py`.
Deploy: `python manage.py migrate`, phir `python manage.py test quiz.tests_reminders`.
