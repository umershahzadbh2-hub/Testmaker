# Har school ki apni Gemini key

Har School ki apni Gemini API key ho sakti hai. Jis school ki key na ho wo `.env` wali global `GEMINI_API_KEY` use karta hai (fallback).

## Key kaise lagayein
Django admin -> **Schools** -> school kholein -> **Gemini API key (is school ki)** mein key paste karein -> Save.
- Key DB mein **encrypt** hoti hai aur dobara screen par nahi aati (sirf `AIza…xyz1` jaisa hissa dikhta hai).
- Hatane ke leye "apni key hata do" tick karein -> global key use hogi.
- List mein "Apni Gemini key" ka tick dikhta hai. Action **"Chuni hui schools ki Gemini key test karo"** se key jaanch sakte hain (token kharch nahi hote).

## Kaise kaam karta hai
- Generate, regenerate aur kitab ke chapters dhoondne, teeno mein AI call us user ke school ki key se hoti hai (`quiz/services.py` -> `_gemini_key()`).
- Agar school ki apni Gemini key hai to `AI_PROVIDER` kuch bhi ho, us school ke liye Gemini hi chalega.
- Kharcha (AIUsage) pehle ki tarah school ke naam likha jata hai.

## Zaroori
- `.env` mein `FIELD_ENCRYPTION_KEY=<lambi random string>` ek dafa likhein aur mehfooz rakhein. Na likhein to `SECRET_KEY` se encryption banti hai; wo badli to saved school keys parhi nahi jayengi (global key par chalega, admin mein "parhi nahi ja sakti" likha aayega) aur dobara likhni paregi.
- Deploy ke baad migration chalayein: `python manage.py migrate` (0013_school_gemini_key).
- Billing: school ki apni key par Google ka bill seedha us school ke account se aata hai.

Tests: `python manage.py test quiz.tests_school_key`

## Ek school ki kai keys
- TM Admin app: school par tap -> **Add Gemini key** (har key ke liye dobara). Django admin mein ek line mein ek key.
- Zyada se zyada 10 keys. Pehli key ki limit/quota khatam ho ya wo qabool na ho to agli khud chalti hai.
- School ki sari keys nakam hon to global key **istemal nahi** hoti.
- Google ki limit project ke hisaab se hoti hai: ek hi project ki do keys ki limit saanjhi hoti hai.
- "Test" sirf yeh dekhta hai ke key qabool hai, quota nahi.
