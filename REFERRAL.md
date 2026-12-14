# Referral (Step 20): doosre school ko bulao, 1 mahina free

## Kaise chalta hai
1. Har school ka apna code hai (8 huruf, jaise `K7M2QX4P`). School admin **🎁 Referral** page par code aur share link dekhta hai
   (`/referral/`), WhatsApp par bhej bhi sakta hai.
2. Naya school signup par code likhta hai, ya link (`/signup/?ref=CODE`) kholta hai to code khud bhar jata hai.
   Galat code ho to signup nahi hota aur saaf paigham aata hai. Code khali chhorna theek hai.
3. Naya school **pehli asal payment** kare (Subscription jis ki rakam > 0 aur source `admin` ya `payment`)
   to bulane wale school ko `REFERRAL_REWARD_DAYS` (default 30) din milte hain:
   - bulane wala paid plan par hai (muddat wala): usi plan ki muddat 30 din barh jati hai;
   - bulane wala Free par hai: us ko wohi plan 30 din free milta hai jo naye school ne kharida
     (Subscription source = `referral`, rakam 0, is liye revenue mein nahi ginti);
   - bulane wale ka plan pehle se bila muddat hai: kuch nahi barhta, referral "skipped" likha jata hai.
4. Trial, rakam 0 wali ya referral wali subscriptions "payment" nahi ginti jatin.

## Misuse se bachao
- School apna hi code istemal nahi kar sakta.
- Ek naya school sirf ek referral se juda ho sakta hai (database mein `OneToOne`).
- Reward ek referral par sirf ek baar (status `pending` -> `rewarded`/`skipped`).
- Ek school ke zyada se zyada `REFERRAL_MAX_REWARDS` (default 12) reward; 0 = bila had.
- Referral signup ka IP `Referral.signup_ip` mein save hota hai. Django admin (Referrals) mein dekh kar shak wale
  (ek hi IP se kai schools) pakre ja sakte hain.

## Settings (.env)
| Naam | Default | Matlab |
|---|---|---|
| `REFERRAL_REWARD_DAYS` | 30 | reward ke din (0 = referral reward band) |
| `REFERRAL_MAX_REWARDS` | 12 | ek school ke zyada se zyada reward (0 = bila had) |

## Files
- `quiz/referral.py`: code banana, attach, reward ka poora logic
- `quiz/signals.py`: Subscription banne par `referral.reward_on_payment` (Feature 19 ke online payment ke baad bhi
  khud kaam karega, kyun ke wo bhi Subscription banata hai)
- `quiz/models.py` + `migrations/0016_referral.py`: `Referral` model, `School.referral_code`, `Subscription.source=referral`
- `quiz/forms.py`: `SignupForm` (web aur API dono)
- `templates/quiz/referral.html`, `templates/registration/signup.html`
- `quiz/tests_referral.py`

## API (teacher app)
- `POST api/teacher/register/` mein ab optional `referral_code` bhi ja sakta hai.
- `GET api/teacher/referral/` (sirf school admin): `{code, link, reward_days, invited, paid, pending, days_earned, referrals[]}`

## Deploy
`python manage.py migrate` (migration 0016). Tests: `python manage.py test quiz.tests_referral`
