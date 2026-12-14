# Study Buddy Agent 📚

## התחלה מהירה

0. **פעם אחת בלבד – התקנה** (Python 3.10 ומעלה), מתוך התיקייה `study-buddy-agent`:
   ```powershell
   py -3.13 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
1. אם אין קובץ `.env`, מעתיקים את `.env.example` ל-`.env`. פותחים אותו ומדביקים את המפתח אחרי `GOOGLE_API_KEY=`
   (מפתח יוצרים ב-[Google AI Studio](https://aistudio.google.com/apikey)).
   ברשת של NetFree מורידים גם את ה-`#` מתחילת השורה `NETFREE_CA_CERT=...` (ראו "פתרון בעיות").
2. לוחצים פעמיים על `run_app.bat`. הדפדפן ייפתח ב-`http://localhost:8501`.
3. בשדה **Materials folder** משאירים/כותבים `sample_materials`.
4. בוחרים **API** ולוחצים **Run**.

המדריך יוצג על המסך וגם יישמר ב-`output/study_guide_api.md`.
משורת הפקודה: `run_cli.bat sample_materials --mode api`
(ב-PowerShell עם `.\` בהתחלה: `.\run_cli.bat sample_materials --mode api`).
אין צורך להפעיל את ה-venv – קבצי ה-bat משתמשים ישירות ב-`.venv\Scripts\python`.

---

סוכן AI שמקבל תיקייה של חומרי לימוד, סורק אותה, מחליט בעצמו אילו קבצים לקרוא,
וכותב **מדריך למידה בעברית** (`study_guide.md`) שכולל:

- סיכום קצר לכל נושא
- רשימת מושגי מפתח, עם הגדרה של שורה אחת לכל מושג
- 5 שאלות תרגול עם תשובות

סוגי קבצים נתמכים: `md`, `txt`, `py`, `pdf`, `pptx`. קבצים מסוג אחר מדולגים.

**המטרה של הפרויקט:** לממש את **אותו סוכן פעמיים** ולראות איפה נמצא ה-harness:

| גרסה | קובץ | איפה ה-harness? |
|------|------|-----------------|
| 1 – Gemini API ישירות | `api_agent.py` | **בקוד שלי** – הלולאה כתובה במפורש |
| 2 – Google ADK | `adk_agent.py` | **בתוך הספרייה** – ADK מריץ את הלולאה |

---

## מבנה הפרויקט

```
study-buddy-agent/
├── shared.py         – קוד משותף: הגדרות, הנחיית המערכת, 3 הכלים, בדיקת נתיבים, מבנה התוצאה
├── api_agent.py      – גרסה 1: Gemini API + לולאת סוכן שכתובה ידנית
├── adk_agent.py      – גרסה 2: Google ADK (Agent, Runner, Session)
├── main.py           – שורת פקודה + הלוגיקה המשותפת ל-CLI ול-UI
├── app.py            – ממשק Streamlit פשוט
├── sample_materials/ – 4 קבצי דוגמה (md, py, pdf, pptx) על מבני נתונים ב-Python
├── output/           – לכאן נשמרים מדריכי הלמידה
├── requirements.txt
└── .env.example
```

שתי הגרסאות משתמשות **באותה הנחיית מערכת, באותו מודל ובאותם 3 כלים** (מ-`shared.py`).
כך כל הבדל בתוצאה נובע רק מה-harness.

---

## התקנה

נדרש **Python 3.10 ומעלה** (בגלל google-adk). נבדק עם Python 3.13.

> ב-Windows ייתכן ש-`python` מפעיל גרסה ישנה. אפשר לבדוק עם `py -0p`
> ולבחור גרסה עם `py -3.13`.

```powershell
cd study-buddy-agent
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### הגדרת מפתח API

1. יוצרים מפתח ב-[Google AI Studio](https://aistudio.google.com/apikey).
2. מעתיקים את `.env.example` ל-`.env` וממלאים:

```
GOOGLE_API_KEY=המפתח-שלך
```

שתי הספריות (google-genai ו-google-adk) קוראות את `GOOGLE_API_KEY` **בעצמן**,
כך ששתי הגרסאות עובדות עם אותו מפתח, והמפתח לא מופיע בקוד בשום מקום.
(גם `GEMINI_API_KEY` עובד. אם שניהם מוגדרים, `GOOGLE_API_KEY` גובר.)
הקובץ `.env` נמצא ב-`.gitignore` ולא יעלה ל-git.

**החלפת מודל בלי לשנות קוד:** מוסיפים ל-`.env` את השורה `GEMINI_MODEL=...`.
ברירת המחדל היא `gemini-3.6-flash`, מודל Flash יציב (לא preview) שזמין ב-free tier.

---

## הרצה

### שורת פקודה

```powershell
python main.py sample_materials              # ברירת מחדל: שתי הגרסאות
python main.py sample_materials --mode api   # רק גרסת ה-API
python main.py sample_materials --mode adk   # רק גרסת ה-ADK
python main.py "C:\path\to\my\materials" --mode both
```

במצב `both` מורצת קודם גרסת ה-API, אחריה הפסקה קצרה (בגלל מגבלות ה-free tier),
ואז גרסת ה-ADK. התוצאות נשמרות ב-`output/study_guide_api.md` וב-`output/study_guide_adk.md`,
ובסוף מודפסת טבלת השוואה: מספר סבבים, קבצים שנקראו, זמן וטוקנים.

כל גרסה מדפיסה תוך כדי ריצה מה הסוכן עושה בכל סבב, למשל:

```
  [API] turn 1: list_files()
  [API] turn 2: read_document(stacks.md), read_document(queues.pdf), ...
  [API] turn 3: save_study_guide(3120 chars)
  [API] turn 4: text answer
```

### ממשק Streamlit

```powershell
streamlit run app.py
```

בממשק בוחרים תיקייה ואת הגרסה (API / ADK / שתיהן) ולוחצים Run.
במצב "שתיהן" כל מדריך מוצג בלשונית משלו, וטבלת ההשוואה מתחתן.
`app.py` רק מצייר את המסך. הלוגיקה (`run_agents`, `comparison_rows`) נמצאת ב-`main.py`
ומשותפת ל-CLI, כך שאפשר להחליף את הממשק (למשל ל-React) בלי לגעת בסוכן.

---

## ההבדל בין שתי הגרסאות: איפה נמצא ה-harness?

המודל לבדו לא "זוכר" כלום ולא מריץ כלום. בכל קריאה הוא מקבל את כל ההיסטוריה,
ומחזיר **טקסט** או **בקשה להפעיל פונקציה** (`function_call`).
ה-**harness** הוא כל מה שמסביב והופך את המודל לסוכן:

1. **הלולאה** – לקרוא למודל שוב ושוב עד שהוא מסיים
2. **הרצת כלים** – כשהמודל מבקש כלי, להריץ את הפונקציה האמיתית
3. **ניהול היסטוריה** – לשמור את כל השיחה ולשלוח אותה בכל סבב
4. **הגבלת סבבים** – לעצור מודל שלא מסיים

**ב-`api_agent.py`** כל אלה כתובים בקוד (מסומנים בהערות `HARNESS:`).
ה-automatic function calling של google-genai **מבוטל במפורש**
(`AutomaticFunctionCallingConfig(disable=True)`), כדי שהלולאה תהיה שלי ולא של הספרייה.
הכלים מוגדרים ידנית כ-`FunctionDeclaration` עם JSON Schema.

**ב-`adk_agent.py`** אין לולאה בכלל. מגדירים `Agent` (מודל, הנחיה, כלים),
ו-`Runner.run_async` עושה את כל העבודה. ADK בונה את הגדרות הכלים לבד
מהחתימה ומה-docstring של הפונקציות. הקוד רק "צופה" באירועים (events) שחוזרים.
ההערות `ADK DOES FOR YOU:` מצביעות על מה שהספרייה עושה במקומי.

### טבלת מיפוי מושגים

| מושג | `api_agent.py` (ידני) | `adk_agent.py` (ADK) |
|------|----------------------|----------------------|
| הגדרת כלי | `types.FunctionDeclaration` + JSON Schema כתוב ביד | פונקציית Python רגילה; הסכמה נוצרת מה-signature וה-docstring |
| **function_call** | `response.function_calls` – אני בודק ומריץ | `event.get_function_calls()` – ADK כבר מריץ לבד |
| **function_response** | `types.Part.from_function_response(...)` – אני בונה ומוסיף להיסטוריה | ADK בונה ומוסיף לבד |
| **הלולאה** | `while turns < MAX_TURNS:` בקוד שלי | בתוך `Runner.run_async(...)` |
| הגבלת סבבים | המונה `turns` ב-while | `RunConfig(max_llm_calls=MAX_TURNS)` |
| **callback** (בדיקה לפני הרצת כלי) | בדיקת נתיב בתוך `read_document` (`resolve_safe_path`) | `before_tool_callback=block_outside_paths`: החזרת dict מדלגת על הכלי |
| **session** (היסטוריה) | הרשימה `contents` שאני מנהל | `InMemorySessionService` + `Session` |
| retry על 429/503 ו-timeout | `_generate_with_retry()` כתוב ביד | `RetryingGemini`: הרחבה של מחלקת המודל של ADK (ראו למטה) |
| טיפול בשגיאת כלי | `_execute_tool()` מחזיר dict של שגיאה | הכלים ב-`shared.py` מחזירים dict של שגיאה |

> בפרויקט הזה, ב-ADK בדיקת הנתיב קיימת **פעמיים**: ב-callback וגם בתוך הכלי עצמו.
> זו "הגנה כפולה" – גם אם ה-callback יוסר, הכלי עדיין לא יקרא קבצים מחוץ לתיקייה.

> **הרחבה של ה-harness המוכן:** ל-ADK יש retry מובנה (`HttpRetryOptions`), אבל הוא מחליט
> לפי קוד השגיאה בלבד. הוא לא מבחין בין 429 של מכסה לדקה (שכדאי לחכות לה) לבין 429 של
> מכסה יומית (שאין טעם לחכות לה), והוא מדווח על ההמתנות רק ללוג. לכן `adk_agent.py` יורש
> את מחלקת המודל של ADK (`RetryingGemini(Gemini)`) ועוטף כל קריאה באותה `RetryPolicy`
> שגרסת ה-API משתמשת בה. ADK עדיין מריץ את הלולאה, ואנחנו מחליפים רק חלק קטן אחד ממנה.
> כך בדרך כלל מתאימים harness מוכן לצרכים שלך.

### למה Gemini?

Gemini נבחר כי יש לו free tier נגיש. **המושגים זהים לגמרי** בעבודה עם Claude (Anthropic API):
`function_call` נקרא שם `tool_use`, `function_response` נקרא `tool_result`,
ולולאת הסוכן נראית אותו דבר – שולחים היסטוריה, מריצים את הכלים שהמודל ביקש,
מחזירים את התוצאות, וחוזרים עד שמתקבלת תשובה טקסטואלית.

---

## בדיקת המגבלות האמיתיות שלך ב-free tier

המגבלות משתנות לפי מודל ולפי חשבון, ו-Google לא מתחייבת למספרים קבועים.
המקום המדויק לבדוק הוא החשבון שלך ב-AI Studio:

1. נכנסים ל-[Google AI Studio](https://aistudio.google.com) עם אותו חשבון שיצר את המפתח.
2. פותחים את דף ה-**Rate Limit** (או **Usage**) מהתפריט: [aistudio.google.com/rate-limit](https://aistudio.google.com/rate-limit).
3. מחפשים את המודל שבשימוש (`gemini-3.6-flash` או מה שהוגדר ב-`GEMINI_MODEL`) ובודקים:
   - **RPM** – בקשות לדקה
   - **TPM** – טוקנים לדקה
   - **RPD** – בקשות ליום
4. כדאי לדעת:
   - המגבלות הן **לכל project**, לא לכל מפתח – כמה מפתחות באותו project חולקים את אותה מכסה.
   - המכסה היומית (RPD) מתאפסת בחצות לפי שעון האוקיינוס השקט (Pacific time).

**כמה בקשות הסוכן צורך?** ריצה של גרסה אחת היא בדרך כלל 4–6 קריאות למודל
(מקסימום `MAX_TURNS = 10`). מצב `both` צורך בערך פי שניים. מספר הסבבים בפועל מופיע בטבלת ההשוואה.

---

## פתרון בעיות

### שגיאת תעודת SSL (`CERTIFICATE_VERIFY_FAILED`) – NetFree

NetFree מיירט את תעבורת ה-SSL עם תעודה משלו. יש כאן שתי בעיות:
1. צריך לסמוך על תעודת NetFree.
2. Python 3.13 בודק תעודות במצב "strict", ותעודת NetFree נכשלת בבדיקה הזו
   (`CA cert does not include key usage extension`) גם כשסומכים עליה.

**הפתרון:** מוסיפים ל-`.env` את הנתיב לתעודת NetFree:

```
NETFREE_CA_CERT=C:\ProgramData\NetFree\CA\netfree-ca-bundle-curl.crt
```

(אם הקובץ נמצא במקום אחר, מורידים את התעודה מאתר NetFree ומכוונים אליה. אפשר PEM או DER.)

מה הקוד עושה עם זה (ב-`shared.py`, הפונקציות `setup_environment` ו-`http_options`):
- בונה קובץ אחד שמכיל את תעודות ה-CA הציבוריות (certifi) ואת תעודת NetFree.
- בונה `SSLContext` מהקובץ הזה, ומכבה **רק** את הדגל `VERIFY_X509_STRICT`.
  שרשרת התעודות ושם השרת עדיין נבדקים במלואם.
- מעביר את ה-context לשתי הגרסאות דרך `HttpOptions` של google-genai:
  ב-API ל-`genai.Client`, וב-ADK ל-`Gemini(client_kwargs=...)`.

בלי `NETFREE_CA_CERT` לא משתנה כלום, וההתנהגות היא ברירת המחדל של הספריות.

### שגיאה 429 (`RESOURCE_EXHAUSTED`) ו-503

429 פירושה שהמכסה של ה-free tier נוצלה, ו-503 פירושה שהמודל עמוס.
שתי הגרסאות משתמשות באותה מדיניות ניסיונות חוזרים (`RetryPolicy` ב-`shared.py`):
- **503, או 429 של מכסה לדקה** – ממתינים ומנסים שוב, עד 4 פעמים (5, 10, 20, 40 שניות).
  אם השרת מבקש לחכות זמן מסוים (`retryDelay`), ממתינים לפחות כמה שהוא ביקש.
- **429 של מכסה יומית** – לא מנסים שוב, כי זה לא יעזור. מוצגת מיד הודעה ברורה
  שהמכסה היומית נגמרה ומתאפסת בחצות שעון Pacific (בערך 10:00 שעון ישראל).
  גם אם השרת מבקש לחכות יותר מדקה, מוצגת הודעה ברורה במקום המתנה ארוכה.

כל המתנה כזו מוצגת בזמן אמת, גם בטרמינל וגם בתיבת הסטטוס ב-Streamlit, למשל:
`[API] 503 model overloaded - retrying in 5s (retry 1)`.

אם השגיאה ממשיכה:
- מריצים גרסה אחת בכל פעם (`--mode api` או `--mode adk`) במקום `both`.
- מחליפים מודל ב-`.env`, למשל `GEMINI_MODEL=gemini-3.5-flash-lite`.
  לכל מודל יש מכסה נפרדת. בודקים את המכסות בדף ה-Rate Limit (ראו למעלה).

### הריצה "נתקעת" (timeout)

לכל קריאה למודל יש מגבלת זמן של 120 שניות (`MODEL_TIMEOUT_SECONDS` ב-`shared.py`).
אם החיבור נתקע, הקריאה נעצרת ומנוסה פעם אחת נוספת. אם גם היא נתקעת,
מוצגת הודעה ברורה ("The model did not answer within 120s") במקום המתנה אינסופית.

### שגיאות נוספות
- **400 / API key not valid** – בודקים את `GOOGLE_API_KEY` ב-`.env`.
- **404 / model not found** – בודקים את שם המודל ב-`GEMINI_MODEL`.

---

## מגבלות ידועות

- **PDF סרוק** (תמונה של טקסט) – pypdf מחלץ רק טקסט אמיתי, לא מבצע OCR.
  במקרה כזה הכלי מחזיר הודעה ברורה ("No text found..."), והסוכן ממשיך לקבצים האחרים.
- **מצגות שרובן תמונות** – python-pptx קורא רק טקסט מתיבות טקסט, טבלאות והערות דובר.
  תמונות, גרפים ו-SmartArt לא נקראים.
- **קבצים ארוכים** – טקסט מעל 20,000 תווים (`MAX_CHARS_PER_FILE`) נחתך, והסוכן מקבל על כך הודעה.
- **קבצים בפורמטים אחרים** (docx, תמונות וכו') – מדולגים.
- רק ריצה אחת בכל רגע: בזמן ריצה כפתור Run מושבת, וניסיון להתחיל ריצה נוספת (גם מלשונית אחרת) נחסם.
  במצב `both` משך הריצה כולל את ההפסקה בין הגרסאות.
- ב-Streamlit הסוכן רץ ב-thread ברקע, כדי שריענון של הדף לא יתחיל אותו מחדש.
  אם סוגרים את הדפדפן באמצע, הריצה ממשיכה עד הסוף (וצורכת מכסה); כדי לעצור אותה, סוגרים את החלון השחור.
- איכות המדריך תלויה במודל. מודלי Flash-Lite זולים ומהירים יותר, אבל עלולים לכתוב פחות לעומק.
