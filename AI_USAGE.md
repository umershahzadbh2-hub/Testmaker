# AI token aur kharcha tracking (Step 31)

Har kamyab AI call (Gemini ya Anthropic) ke baad token aur kharcha **AIUsage** mein likha jata hai: kis school, kis user, kis job ka, input/output tokens, aur kharcha (USD).
Hisaab likhne mein koi ghalti ho to sawal banana kabhi nahi rukta.

## Qeematein (zaroor check karein)
Kharcha = tokens x qeemat (USD per 10 lakh tokens). Default sirf andaza hain; apne provider ki asal qeemat `.env` (ya GitHub Secrets/Variables) mein likhein:

```
AI_PRICE_INPUT_PER_M=0.10      # jo provider chal raha ho uska input
AI_PRICE_OUTPUT_PER_M=0.40     # jo provider chal raha ho uska output
# ya alag alag: GEMINI_PRICE_IN / GEMINI_PRICE_OUT / ANTHROPIC_PRICE_IN / ANTHROPIC_PRICE_OUT
USD_TO_PKR=280                 # rupay mein dikhane ke liye
```
Kharcha call ke waqt ki qeemat se save hota hai, is liye qeemat badalne se purana hisaab nahi badalta.

## Kahan dikhta hai
- Web: `/usage/` (school admin ke nav mein "AI Usage"): is mahine ka kul, teacher-wise, pichle 6 mahine.
- Har job ke page par: us job ke calls, tokens aur kharcha.
- API: `GET /api/teacher/usage/` (sirf school admin).
- Django admin: **AI usages** (sirf dekhne ke liye, school/provider se filter).
- Step 32 ke liye tayyar: `aiusage.platform_by_school()` sab schools ka kharcha deta hai.

## Nazar rakhein
- Sirf wahi calls ginti mein aati hain jinka jawab server ne diya (token ginti usi mein hoti hai). Network error par token nahi hote.
- Retry hone wali calls alag alag likhi jati hain (har jawab ka kharcha hota hai).

Tests: `python manage.py test quiz.tests_aiusage`
