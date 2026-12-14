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


## Sawal ki quality (teacher ko masla na ho)
Teacher sawal khud nahi likhta, is liye server save karne se pehle har AI sawal ko jaanchta hai (`quiz/services.py`):
- **Prompt**: sirf kitab ke pages se, mukammal (page/figure ka hawala nahi), saaf zaban, MCQ mein 4 alag options, "All of the above" nahi, har sawal ka model answer.
- **Evidence**: AI har sawal ke saath kitab ka asal jumla (`evidence`) deta hai. Agar text-wale pages mein wo jumla nahi milta (60% se kam lafz) to sawal reject hota hai (banaya hua jawab).
- **Reject**: adhoora sawal (8 harf se kam), page/figure/"passage" ka hawala, "All/None/Both of the above", 300 harf se lambe options, khali ya bohat chhota model answer.
- **Paper mein kami nahi**: reject hone wale sawal ki jagah naye sawal khud bante hain.
  1. Har chapter ke liye `AI_TOPUP_CALLS` (default 5) calls kami poori karti hain. Reject hone ka andaza rakh kar thode ziyada sawal maange jate hain, save sirf zaroorat tak hota hai.
  2. Phir bhi kami rahe (kisi chapter se kam sawal nikle) to baqi chune hue chapters se wahi kami poori hoti hai (sab se bare chapter se shuru), taake tadad poori ho.
  3. Phir bhi poori na ho to job ke message mein "Kami" likha aata hai. Scanned (image) pages mein evidence ki jaanch nahi hoti, baqi sab jaanch hoti hai.
- Temperature kam rakhi gayi hai (Gemini 0.2, Anthropic 0.3) taake jawab kitab ke qareeb rahein.
Teacher phir bhi Review mein approve / "Make new" / Remove karta hai.
