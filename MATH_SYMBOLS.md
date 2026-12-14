# Math aur science symbols (Step 9)

Fractions, powers, roots, Greek harf aur chemical equations ab web page, browser print aur **PDF** (paper + answer key) mein
sahi shakal mein chhapte hain. Sawal ke text mein sirf seedhi si likhai hoti hai; naya database field ya migration **nahi** hai.

## Kaise likhein
Math `$ ... $` ke andar (`\( ... \)` bhi chalta hai). Chemistry `ce{ ... }` mein.

| Likhein | Nateeja |
|---|---|
| `$x^2 + 3x - 4 = 0$` | x² + 3x − 4 = 0 (power upar) |
| `$x_1 + x_{10}$` | x₁ + x₁₀ (number neeche) |
| `$frac{a+b}{2}$` | a+b upar, 2 neeche (lakeer ke sath) |
| `$sqrt{x+1}$`, `$sqrt[3]{8}$` | √ aur 3rd root |
| `$pi r^2$`, `$theta$`, `$Delta$` | π r², θ, Δ |
| `$a <= b$`, `$a >= b$`, `$a != b$` | ≤  ≥  ≠ |
| `$3 times 4$`, `$6 div 2$`, `$+-$` | ×  ÷  ± |
| `$x -> 0$`, `$30^\circ$` | →  30° |
| `ce{H2O}`, `ce{Ca(OH)2}` | H₂O, Ca(OH)₂ (element ke baad ka number khud neeche) |
| `ce{2H2 + O2 -> 2H2O}` | 2H₂ + O₂ → 2H₂O (shuru ka number coefficient, neeche nahi) |
| `ce{Fe^3+}`, `ce{SO4^2-}`, `ce{Na+ + Cl- -> NaCl}` | charge upar |
| `ce{N2 + 3H2 <=> 2NH3}` | ⇌ |

- Aam text mein `$` ka koi asar nahi: "Rs. $5 aur $10" jaisa likha sahi rehta hai. Asal `$` chahiye to `\$` likhein.
- Pehle se paste kiye hue H₂O, x², 10⁻³ bhi PDF mein sahi chhapte hain.
- Backslash wale naam (`\frac`, `\sqrt`, `\pi`, `\times` ...) bhi chalte hain. Bina backslash wale naam is liye rakhe gaye
  ke AI ke JSON jawab mein `\f`, `\t`, `\n` bigad jate hain.

## Teacher ke liye
Sawal add / edit / review-edit ke page par **Formula / symbols** ke button hain (x², x₂, a/b, √, H₂O, π, ≤ ...).
Jis box mein cursor ho usi mein lagte hain, aur neeche **preview** wohi shakal dikhata hai jo print/PDF mein aayegi
(preview server ke usi renderer se aata hai: `POST /math/preview/`).

## AI se bane sawal
`services.SYSTEM` aur `pastpaper.SYSTEM` mein yahi notation likhne ki hidayat hai, is liye AI ke formula wale sawal khud sahi aate hain.

## Kahan kya hai
| Cheez | Jagah |
|---|---|
| Parser + HTML / PDF / plain renderer (Django ke baghair) | `quiz/mathtext.py` |
| Template filters `\|math`, `\|mathplain` | `quiz/templatetags/mathfmt.py` |
| HTML ki CSS | `templates/quiz/_mathcss.html` (base.html aur paper_print.html mein) |
| Toolbar + preview | `templates/quiz/_mathbar.html` |
| PDF | `quiz/pdf.py` (`PM()`; sawal, options aur answer key) |
| PDF ka Unicode font | `assets/math/DejaVuSans.ttf` (+ Bold, licence `DEJAVU_LICENSE.txt`); `PDF_MATH_FONT` se badal sakte hain |

## PDF font
Greek, √, →, ≤ Helvetica mein nahi hote. Is liye `assets/math/DejaVuSans.ttf` register hota hai. Font na mile to
ASCII roop likha jata hai (`sqrt(x)`, `<=`, `pi`) — dibbe (■) nahi aate.
**Urdu** paper mein sub/super ke Unicode harf Urdu font mein nahi hote, wahan seedha roop aata hai: `x²`, `H_2O`, `x^(n+1)`.
(Mixed Urdu + stacked fraction ke liye browser print behtar hai.)

## Deploy
Naya migration nahi, naya pip package nahi. Sirf code aur `assets/math/` folder lagayein.
Jaanch: ek MCQ mein `$frac{a+b}{2}$` aur `ce{2H2 + O2 -> 2H2O}` likh kar paper ka "Print" aur "Download PDF" dono kholein.

## Abhi shamil nahi
- Teacher App (Flutter) ke andar sawal ki list/edit screens mein notation seedha text dikhti hai
  (print/PDF wale pages jo WebView/server PDF se aate hain wo sahi hain).
- Stacked fraction PDF mein nahi: wahan `a/b` (chhote numbers) ya `(a+b)/2` likha jata hai.
- Diagram / figure (Step 8) alag hai.

Tests: `python manage.py test quiz.tests_mathtext`
