# Test Maker: ek jaisi zaban (Roman Urdu)

Web aur app mein naya text likhte waqt yahi alfaz istemal karein. Purane English alfaz dikhein to inhi se badal dein.

| English / purana lafz | Hamesha yeh likhein |
|---|---|
| Job | Sawal banane ki request |
| Start | Shuru karein |
| Cancel (request/kaam) | Radd karein |
| Retry | Dobara koshish karein |
| Regenerate | Naya sawal banao |
| Scope | Kitab ka hissa |
| Approve | Manzoor karein |
| Approved | Manzoor |
| Pending | Review baqi |
| Reject / Delete (sawal) | Radd karein |
| Delete (kitab, paper, chapter, template) | Hatayein |
| Edit | Theek karein |
| Book | Kitab (nav mein "Kitabein") |
| Question(s) | Sawal |
| Questions bank | Sawalon ka bank |
| Preset | Tayyar settings |
| Template (paper) | Paper template |
| AI Usage | AI ka kharcha |
| Queued / Running / Done / Failed / Cancelled | Intizar mein / Chal rahi hai / Mukammal / Nakam / Radd |

Jo lafz English hi rahenge (aam istemal ke): Home, Save, Logout, Plan, Teacher, PDF, Print, MCQ, Short, Long, Quick Paper, AI.

Nav ke lafz: Quick Paper, Kitabein, Sawal, Paper, Mazameen, Paper templates, Teachers, Tayyar settings, Plan, AI ka kharcha.

Dhyan: model ke `choices` ke labels na badlein (migration banti hai). Template mein `{% load glossary %}` aur `|job_status` filter istemal karein.
Teacher App abhi English UI (l10n.dart) par hai; usay alag se dekhein.
