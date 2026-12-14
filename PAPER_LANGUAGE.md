# Paper ki zaban: English / Urdu (RTL) / dono

Font: Jameel Noori Nastaleeq (`webfonts/JameelNooriNastaleeq.ttf`) pehle se web print page aur app mein lagta hai.

Print page par `?lang=` : `en` (purana), `ur` (poora RTL: headings, hidayat, labels Urdu mein), `bi` ("English / اردو" headings).
`lang` na ho to sawalon se pata lagta hai: aadhe se zyada sawal Urdu hon to `ur`, warna `en`.
Sawal ka apna text jaisa likha ho waisa hi chhapta hai (har sawal `dir="auto"`). Paper template ke apne section naam badalte nahi.

- Web: Paper page par "اردو paper" aur "English + اردو" buttons.
- App: Paper ki output sheet ke upar Auto / English / اردو / Both. Urdu aur Both PDF ki jagah server ka print page kholte hain.
- API: `GET /api/teacher/papers/<id>/print-link/?type=paper|key&lang=en|ur|bi` (jawab mein `lang` wapas aata hai).
- Award list abhi English hi hai.

Code: `quiz/paper_lang.py`. Tests: `python manage.py test quiz.tests_paper_lang`.
Agla qadam (abhi nahi bana): har sawal ka Urdu/English tarjuma AI se, taake ek hi sawal dono zabanon mein chhape.
