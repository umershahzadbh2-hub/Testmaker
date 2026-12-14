# Teacher App (Flutter, Android)

Test Maker ki web site ka Teacher app. Phase wise banti hai (Teacher_App_Master_Plan.pdf).

## APK kaise banti hai
GitHub par **Actions -> Build Teacher APK -> Run workflow**. Khatam hone par artifact **teacher-apk** se `app-release.apk` utaaren.

Workflow `.github/workflows/build_teacher_apk.yml` ke `env` mein 3 cheezen badalni hain (ek hi jagah):

- `API_BASE`: aap ke server ka address (https://...). Chahein to repo secret `TEACHER_API_BASE` mein rakhein. App ke andar kahin dikhta nahi.
  - **Link badalna (APK dobara banaye baghair):** login screen par school icon ko lamba dabayein, naya `https://...` link likhein, `Test` dabayein, phir `Save`. `Default` build wale link par wapas le jata hai. Link na ho to login par "Server ka link set karein" button aata hai. Sirf HTTPS chalta hai.
- `APP_ID`: abhi `com.testmaker.teacher.app` (placeholder)
- `APP_NAME`: abhi `Teacher App` (placeholder)

Android ka `android/` folder repo mein nahi rakhte: workflow `flutter create` se banata hai aur `tool/patch_android.py` se id/naam/INTERNET lagata hai.
Urdu font `webfonts/JameelNooriNastaleeq.ttf` build ke waqt `assets/fonts/` mein copy hota hai.

## Local build (optional)
```
flutter create --org com.testmaker.teacher --project-name teacher_app --platforms android ../build_app
cp -r lib pubspec.yaml ../build_app/ && rm -rf ../build_app/test
mkdir -p ../build_app/assets/fonts && cp ../webfonts/JameelNooriNastaleeq.ttf ../build_app/assets/fonts/
python3 tool/patch_android.py ../build_app com.testmaker.teacher.app "Teacher App" [path/to/google-services.json]
cd ../build_app && flutter build apk --release --dart-define=API_BASE=https://your-server
```

## Paper wizard (naya paper, 3 aasan qadam)
- Papers tab ka **New paper** seedha wizard kholta hai: **1) Book** (ek tap) -> **2) Chapters** (tick, "Select all") -> **3) Questions**: MCQ / Short / Long ki tadad aur har sawal ke marks, kul sawal aur kul marks neeche live. Presets (Monthly Test waghera), zaban aur mushkil "More options" mein.
- Aakhir mein **Make paper**: server sawal banata hai (`books/<id>/generate/` + `make_paper`), Request screen par progress dikhta hai, phir **Make paper** ek tap se paper bana kar Paper edit khol deta hai.
- Chapters na hon to poori kitab se sawal bante hain. **Teacher khud sawal nahi likh sakta**: sawal sirf AI se bante hain. App se "New question", sawal ka "Edit" aur "Build it yourself" hata diye gaye hain. Galat sawal par Approve / "Make new" (AI se naya) / Remove hi rehte hain.
- Code: `lib/screens/paper_wizard.dart`.

## Phase T4 (Home, Subjects, Books)
- Home: dashboard cards, chal rahe jobs, aaj ki baqi had, shortcuts (pull-to-refresh).
- Books: subject chips, search, page by page list, kitab detail. Admin: Subjects sheet (add/delete), PDF upload (50 MB check, progress, rok dein, dobara koshish), kitab delete.
- Offline: pichla jawab phone mein rehta hai (shared_preferences); net band par purani list + "Net nahi hai" patti. Logout par yeh cache saaf hota hai.

## Phase T5 (Chapters)
- Kitab detail -> Chapters: list (sab ke liye), admin ke liye add/edit (number steppers, overlap par line mein error) aur delete.
- Auto-detect: "page 1 PDF ke kaun se page par" poochta hai, preview dikhata hai (kuch save nahi), theek karke "Sab save karein".

## Phase T6-B (Sawal banao + Progress)
- Kitab detail -> **Sawal banao**: MCQ/Short/Long ki tadad aur har ek ke number, kitab ka hissa (poori / pehla / doosra aadha / chapters tick / page range), zaban, mushkil. Neeche patti mein kul sawal aur kul number live. Phone par hi aam galtiyan pakri jati hain, baqi server batata hai (roz ki had, galat scope, AI ki galti).
- Shuru hote hi **Progress screen**: bar + message, har 3 sec poll. App background mein jaye to polling ruk jati hai aur wapas aate hi foran refresh. Net toote to patti, kaam server par chalta rehta hai.
- **Cancel** (confirm ke sath) aur **Retry** (fail/cancel job dobara; roz ki had nahi ghatti). Server restart se atki job 'Fail' dikhti hai aur Retry milta hai.
- Home ki "Chal rahe jobs" aur kitab ke "Haali jobs" par tap se wahi progress screen.
- Job khatam par "Review karein" button: asli Review screen Phase T7 mein; abhi sirf message dikhta hai.
- Backend mein koi tabdeeli nahi (T6-A ki API).

## Phase T7 (Review)
- Job screen ka "Review karein" aur kitab detail ka "Review" card -> Review screen (job ke sawal, ya kitab ke apne sawal).
- Card: sawal, options (sahi jawab hara), jawab/key points, chapter aur pages. Urdu text khud pehchan kar RTL + Nastaleeq mein.
- **Swipe**: right = approve, left = hatao (5 sec ka Undo; asli delete Undo ke baghair guzarne par hota hai). Lamba dabayein = kai sawal chunein, phir Approve.
- **Sab baqi approve** (menu) par warning: "bina dekhe approve na karein"; server bhi `confirm` ke baghair nahi maanta.
- **Edit**: MCQ mein 4 options aur sahi jawab zaroori, number >= 1, mushkil. "Save + Approve" ya "Sirf save".
- **Naya banao**: AI usi qisam/number ka naya sawal banata hai (pending), AI ki galti saaf message mein.
- Teacher sirf apne sawal badal sakta hai (admin sab); doosron ke sawal par "Sirf dekhein".

## Phase T8 (Question bank, Sawal tab)
- **Sawal tab**: school ka shared bank. Search (400 ms ruk kar), filter: Qisam, Mushkil, Halat (approved/review baqi), Subject, "Mere sawal". Page by page; net band par pichli list + patti.
- Card par tap -> detail. **Apna sawal** (admin: sab): Edit, Approve/Approve wapas lein, Hata dein. **Doosre ka sawal**: sirf dekhna (paper mein lagana T9 mein).
- **Naya sawal** (button): subject, qisam (MCQ/Short/Long), sawal, options A-D + sahi jawab (MCQ mein kam az kam A aur B), jawab/key points, number, mushkil, approved switch. Pehle subject na ho to saaf message (admin ko Subjects sheet khulti hai).
- Urdu sawal/options RTL + Nastaleeq mein.

## Phase T9 (Papers tab)
- **Papers tab**: apne papers (admin: school ke sab), search, subject filter, page by page; card par sawal ginti aur kul number. Net band par pichli list + patti.
- **Naya paper**: (1) AI ki job se (approved sawal), ya Review screen ke menu se "Paper banayein"; (2) khud: naam, exam, class, subject, tareekh, waqt, hidayat, optional random sawal. Ban kar seedha Paper edit khulta hai.
- **Paper edit**: section A/B/C wise sawal, har sawal par Upar/Neeche (usi section mein), Badlein (usi qisam ka dusra approved sawal), Hatayein (bank mein rehta hai). "Sawal shamil karein": chapter/qisam filter aur search ke sath, ek ek karke. Tafseel badalna aur paper hatana menu mein.
- Target number (job wala) se farq ho to narangi warning. Un-approved sawal kabhi nahi lagte (server rokta hai).
- Print/PDF/answer key/award list Phase T10 mein.

## Phase T10 (Print, PDF, Key, Award list)
- Paper edit ke AppBar mein **Print** icon: Paper (PDF), Answer key, Award list.
- **English paper**: server se PDF, phone mein save (documents/pdfs), phir Print (`printing`) ya Share (`share_plus`). Net band ho to pichli save ki hui PDF khulti hai.
- **Urdu paper** (server par PDF nahi banta) aur **Award list**: 5 minute ka signed link WebView mein khulta hai (Nastaleeq sahi). AppBar se Print ya PDF share; WebView ka `window.print()` app sambhalti hai.
- Award list ki rows 1 se 100 (default 40). Naye packages: path_provider, share_plus, printing, pdf, webview_flutter.
- "Mere downloads" ki list Phase T14 mein.

## Phase T12 (Push notifications, app side)
- Packages: `firebase_core`, `firebase_messaging`, `flutter_local_notifications` (channel), `app_settings` (phone ki settings kholne ke liye). Code: `lib/services/push.dart`.
- **Channel "Kaam ke updates"** (id `kaam_updates`, importance high), server ke `teacher_push.CHANNEL_ID` wala.
- **Token**: login/register ke baad aur har dafa login ke sath app khulne par `POST push-token/`; FCM token badle to dobara. **Logout** par server ko is phone ka token batate hain (`logout/` mein `push_token`) aur phone ka FCM token bekaar kar dete hain; session khatam hone par bhi token bekaar hota hai, taake purane user ke alert is phone par na aayen.
- **Tap**: app band / background / khuli, teeno haal mein notification par tap -> us job ka **Review**. (Job *fail* ki notification par job ka Progress screen, kyunke wahan "Dobara koshish" hai.) Login na ho to tap bekaar.
- **Foreground**: app khuli ho to upar neeli patti ("Dekhein" ke sath), Home ke chal rahe jobs foran taaza.
- **Ijazat (Android 13+)**: pehli dafa Shell khulte hi saaf wajah wala dialog, sirf ek dafa. Baad mein Account > "Notifications aur battery help": halat, "chalu karein" (inkar par seedha phone ki settings) aur Xiaomi/Oppo/Vivo/Samsung ke liye battery steps. Ijazat na dein to app bilkul theek chalti hai.
- **Firebase setup (aik dafa)**:
  1. Firebase Console par project banayein, **Android app** add karein: package naam bilkul `APP_ID` (abhi `com.testmaker.teacher.app`).
  2. `google-services.json` download karein; uska **poora matn** GitHub repo secret `GOOGLE_SERVICES_JSON_TEACHER` mein daalein (file repo mein na daalein).
  3. Isi project ke **Project settings > Service accounts > Generate new private key** se server ki JSON file lein (T11: `FCM_SERVICE_ACCOUNT_JSON`).
  4. Build chalayein: log mein `Push: ON` dikhna chahiye. Secret na ho to `Push: OFF`, app phir bhi banti hai (Account mein "push shamil nahi" likha aata hai).
  5. Package naam mel na khaye to build jaanbujh kar ruk jati hai aur wajah likhti hai.
- `patch_android.py` ab POST_NOTIFICATIONS/VIBRATE, default channel meta-data, core-library desugaring (flutter_local_notifications ke liye), minSdk 23 (Firebase ke liye) aur (secret ho to) google-services plugin lagata hai.
- Backend mein koi tabdeeli nahi (T11 ki API).

## Phase T13 (Account, Teachers, School profile)
- **Account tab**: profile card (naam badalne ka button), school card (logo + pata), Password badlein, Notifications, Privacy policy (app ke andar), Account delete, Logout. Teacher ko admin wale buttons nazar nahi aate.
- **Teachers** (sirf admin): list, "Naya teacher" (username, naam, aarzi password; "Banayein" se mazboot password; baad mein username/password copy karne ka dialog), switch se activate/deactivate (confirm ke sath).
- **School ki maloomat** (sirf admin): naam, pata, phone, logo (PNG/JPG/WebP, 2 MB; phone par pehle check, server bhi check karta hai), logo hatana.
- **Password**: purana + naya + dobara. Kamyabi par is phone ko naya token milta hai (login bana rehta hai); doosre phones logout. Aarzi password wale teacher ko Account tab par patti aur nav icon par nishan dikhta hai.
- **Account delete**: apna username likh kar + password + akhri tasdeeq. Teacher: zaati data saaf, school ka kaam school ke paas. Akela admin: poora school delete (screen par saaf likha hai). Chal raha job ho to server rok deta hai aur wajah batata hai.
- Backend: T13 ki API (`quiz/views_api.py`), migration: `Profile.must_change_password`.

## Phase T14 (Offline cache, Settings, Help)
- **Account > Settings**: zaban (Roman Urdu / English), Notifications aur battery help, Mere downloads, offline cache saaf (size ke sath), Madad aur FAQ, app version. Zaban badalte hi app naye sire se (Shell dobara) banti hai; login screen par bhi zaban ka button hai. Zaban phone mein yaad rehti hai (logout par bhi).
- **Zaban ka daira**: tabs, Home, Account, Settings, Help, Downloads, Update, aam errors/offline patti English mein badalte hain. Doosri purani screens (Review, Generate...) abhi Roman Urdu mein hi hain aur server ke messages bhi; naye text `lib/l10n.dart` ki lughat mein ya `tr('Roman', 'English')` se jod sakte hain.
- **Offline**: books, chapters, papers, sawal ki lists aur khuli hui paper details pehle se phone mein rakhi jati hain (T4-T9); net band par purana data + patti. Logout par cache aur downloaded PDF dono saaf (doosra user na dekhe).
- **Mere downloads**: save hui paper/key PDF ki list (naam, size, tareekh), tap par Print / Share (net ke baghair bhi), ek ek ya sab hatana.
- **Madad / FAQ**: kaam ka tareeqa (6 qadam), aam sawal, ijazaton ki madad, support ka rabta (phone/email, server se).
- **Update screen**: server ka `TEACHER_APP_MIN_BUILD` is app ke build number se bara ho to app sirf "update karein" screen dikhati hai. Server tak na pahunche to pichli dafa ka jawab chalta hai.
- **Naya release karte waqt**: `pubspec.yaml` ka `version` aur `lib/app_version.dart` dono ek sath badlein (abhi 1.1.0+2).

### Server (.env, sab optional)
```
TEACHER_APP_MIN_BUILD=1          # isse purani app band
TEACHER_APP_LATEST_BUILD=2       # naya version maujood (Settings mein nishan)
TEACHER_APP_UPDATE_URL=https://...   # APK / Play Store ka link
TEACHER_APP_UPDATE_MESSAGE=
TEACHER_SUPPORT_TEXT=Subah 9 se 5 baje
TEACHER_SUPPORT_PHONE=
TEACHER_SUPPORT_EMAIL=
```
`GET /api/teacher/app-info/` bina token ke chalti hai aur is mein koi secret nahi. Koi migration nahi.

## Phase T15 (Polish, security, release)
- Audit list: `T15_AUDIT.md` (repo ki jar mein).
- **App**: global error handler + saaf error widget, text scale hadd (1.3), haptics, page transition, default icon (`tool/make_icon.py`) aur neela launch rang. Apni icon ho to `teacher_app/assets_src/icon.png` (1024x1024) rakh dein.
- **Release**: GitHub > Actions > **Build Teacher Release**. 4 secrets chahiye: `TEACHER_KEYSTORE_BASE64`, `TEACHER_KEYSTORE_PASSWORD`, `TEACHER_KEY_ALIAS`, `TEACHER_KEY_PASSWORD` (aur `TEACHER_API_BASE`). Artifacts: `teacher-aab` (Play Store), `teacher-apk-signed`, `teacher-symbols` (crash report ke liye sambhal kar rakhein).
- Keystore banana (ek dafa, apne computer par; file aur password kahin gum na karein, warna update band ho jati hai):
  `keytool -genkeypair -v -keystore teacher.jks -alias teacher -keyalg RSA -keysize 2048 -validity 10000`
  phir `base64 -w0 teacher.jks` ka nateeja secret `TEACHER_KEYSTORE_BASE64` mein.
- Naya release: `pubspec.yaml` ka version aur `lib/app_version.dart` dono badlein; server par `TEACHER_APP_LATEST_BUILD`.
- Play Store: privacy policy ka web link aur account delete ka link chahiye hota hai (app mein dono maujood hain; web par alag page dena aap ka kaam hai).


## Zaban
App ab sirf English hai (Roman Urdu text aur zaban badalne ke buttons hata diye gaye). Server ke kuch messages abhi Roman Urdu mein aate hain.

## Book Library Step 8 (app 1.3.0)
- Books tab: Global / School / My Books (admin: My & Teachers), subject aur class filter.
- PDF upload teacher ke liye bhi (teacher: apni book, admin: school book). Delete aur chapter edit sirf `can_delete` / `can_edit` wali book par.
- API `books/` mein naye optional params: `scope`, `class`, `subject_name`. Pehle server deploy karein, phir APK.

## Book Library Step 9 (app 1.4.0): camera se scan
- Books tab: Add book -> Upload PDF / Scan with camera / Unfinished scans.
- Google ML Kit document scanner (auto edge crop). Google Play services zaroori; na chale to menu se "Simple camera".
- Pages phone par WebP (chhoti side 1240 px, quality 65), `documents/scans/` mein mehfooz; upload ek ek page, retry aur resume.
- Nayi draft banane aur upload ke liye internet chahiye. Code: `lib/screens/scan_pages.dart`, `lib/services/scan_*.dart`.
