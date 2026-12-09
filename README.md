# Study Buddy Agent

Use Python 3.11 or newer. On Windows, extract the ZIP and double-click `run.bat`, or run:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

Gemini features can use Google AI Studio or the OpenAI-compatible 5abeer API. Choose the provider in **🔐 إعداد مفتاح Gemini** and paste its key there for the current session, or set `GEMINI_API_KEY` / `KHABEER_API_KEY` locally. The 5abeer option uses `https://api.5abeer.ai/v1` and `gemini-4-argon`. Keys entered in the sidebar are not written to the database or project files. Do not paste keys into chat or include them in the project archive. The supplied 5abeer request was accepted by the API, but its response reported temporary network restrictions; wait before retrying. A Google AI Studio key also requires an active Google project.

For a persistent local 5abeer setup, put `KHABEER_API_KEY = "your-key"` in `.streamlit/secrets.toml`. This local file is git-ignored and is always excluded from the downloadable ZIP. 5abeer is selected by default; you can switch providers in the sidebar.

The previously supplied key appeared in chat text. Rotate it in the 5abeer account and replace the local value if it is still active.

The `data` folder contains a working copy of the database and course files from the supplied archive. Keep backups before replacing it.

Open **🧰 أدوات المراجعة** and choose a course and lecture. Prepare flashcards from saved summaries and literal source excerpts without an API call, reveal each answer, and mark it known or needing review. Import questions from saved diagnostic quizzes or generate five new practice questions with the selected provider. Practice gives immediate grading and explanations, with topic and weak-item filters. Progress persists in SQLite separately from diagnostic scores. Deleting a lecture also deletes its review bank and practice history.

Run regression tests with `python -m unittest -q test_quiz_attempts.py test_ui.py test_review_tools.py`.
The UI tests create temporary data and do not modify your courses.

Build another ZIP with `python build_release.py`. It includes the course database and PDFs, excludes secrets and virtual environments, and checks database and archive integrity. See `حالة_التطوير.md` for completed changes and remaining limitations; study planning and OCR are still pending. Source excerpt cards are study prompts, not newly generated model answers; they may show only part of a topic.
