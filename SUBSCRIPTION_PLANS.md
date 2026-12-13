# Subscription plans aur free quota (Step 29)

Har School ka ek **plan** hota hai. Jis school ki koi chalti subscription na ho use **Free** plan milta hai.

## Plans (admin se badlein)
`/admin/` > **Plans**. Migration 0009 teen plan bana deti hai:

| Plan  | Qeemat | AI sawal / mahina | Teachers | Books |
|-------|--------|-------------------|----------|-------|
| Free  | 0      | 300               | 3        | 5     |
| Basic | 1500   | 2000              | 10       | 30    |
| Pro   | 4000   | bila had          | bila had | bila had |

Har had mein **0 = bila had**. `Roz ki generation requests` khali ho to `.env` ki `MAX_JOBS_PER_DAY` chalti hai.

## Kisi school ko plan dena (payment Step 30 mein aayegi)
`/admin/` > **Subscriptions** > Add: school, plan, `expires` (khali = kabhi khatam nahi). Muddat khatam hote hi school khud Free par wapas aa jata hai.
Shell se: `billing.assign_plan(school, plan, days=30)`.

## Kahan lagti hain hadein
- Sawal banana (web + teacher app API): mahine ka quota poore school ke liye; failed/radd jobs ginti mein nahi. Quota khatam: web par paigham, API par `429` aur `code: "quota_exceeded"`.
- Book upload aur teacher add: plan ki had par `403`, `code: "plan_limit"` (API).
- Roz ki requests: har user ki, plan ke mutabiq.

## Naye raste
- Web: `/plan/` (school admin ke nav mein "Plan"): maujooda plan, istemal aur sab plans.
- API: `GET /api/teacher/plan/`: plan, limits, usage, `questions_left`, aur dastiyab plans.

Tests: `python manage.py test quiz.tests_billing`
