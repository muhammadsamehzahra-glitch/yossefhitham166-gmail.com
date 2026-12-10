# Study Buddy Agent

Use Python 3.11 or newer. On Windows, extract the ZIP and double-click `run.bat`, or run:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

AI features can use Google AI Studio, the OpenAI-compatible 5abeer API, or OpenRouter. Choose the provider in **🔑 إعداد API** at the top and paste its key there for the current session, or set `GEMINI_API_KEY`, `KHABEER_API_KEY`, or `OPENROUTER_API_KEY` locally. 5abeer uses `https://api.5abeer.ai/v1` and `gemini-4-argon`. OpenRouter uses its OpenAI-compatible endpoint and defaults to `openai/gpt-4o-mini`; change the model ID in the API settings to use another model available to your account. Keys entered there are kept in the current app session and are not written to the database or project files. A Google AI Studio key requires an active Google project.

For a persistent local 5abeer setup, put `KHABEER_API_KEY = "your-key"` in `.streamlit/secrets.toml`. This local file is git-ignored and is always excluded from the downloadable ZIP. 5abeer is selected by default; you can switch providers from the same **🔑 إعداد API** menu.

The previously supplied key appeared in chat text. Rotate it in the 5abeer account and replace the local value if it is still active.

The `data` folder holds your database and course files. A source-only ZIP does not include it, so the app creates it on first run; add your own lecture files from **📚 المقررات**. Keep backups before replacing it.

Open **🧰 أدوات المراجعة** and choose a course and lecture. Prepare flashcards from saved summaries and literal source excerpts without an API call, reveal each answer, and mark it known or needing review. Import questions from saved diagnostic quizzes or generate five new practice questions with the selected provider. Practice gives immediate grading and explanations, with topic and weak-item filters. Progress persists in SQLite separately from diagnostic scores. Deleting a lecture also deletes its review bank and practice history.

**🗓️ خطة المذاكرة** shows a short plan per upcoming course: days left, the weak quiz topics to review first, and how many cards are marked «محتاجة مراجعة». It only reads recorded exam dates, quiz results and card ratings; it sends nothing to the model provider.

Chat answers and generated questions must include a sentence copied verbatim from the lecture excerpts that supports them. An answer with a missing or paraphrased citation is rejected instead of shown, so page numbers and quotes always come from the actual lecture text. Generated questions you save keep that quote; older saved questions without one still load and can be practiced.

Run regression tests with `python -m unittest -q test_app_logic.py test_quiz_attempts.py test_review_tools.py test_chat_page.py test_study_plan.py test_ui.py test_build_release.py`.
The UI tests create temporary data and do not modify your courses.

Build a release ZIP with `python build_release.py`. By default it contains source, tests and docs only, and excludes secrets, virtual environments and course data; run `python build_release.py --with-data` only to make a private backup that also includes your database and course files. Both modes check for leaked keys and verify archive integrity. See `حالة_التطوير.md` for completed changes and remaining limitations; OCR is still pending. Source excerpt cards are study prompts, not newly generated model answers; they may show only part of a topic.
