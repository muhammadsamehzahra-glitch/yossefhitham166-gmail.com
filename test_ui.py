import builtins
import hashlib
import io
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfWriter
from streamlit.testing.v1 import AppTest


class AppRegressionTests(unittest.TestCase):
    course_id = "00000000-0000-4000-8000-000000000001"
    file_id = "00000000-0000-4000-8000-000000000002"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("app.py", "app_logic.py", "gemini_analysis.py", "quiz_generation.py", "review_tools.py", "chat_page.py"):
            shutil.copyfile(Path(__file__).with_name(name), self.root / name)
        (self.root / "data").mkdir()
        self.db = self.root / "data" / "study_buddy.db"
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""
                CREATE TABLE courses(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                    exam_date TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE course_files(file_id TEXT PRIMARY KEY, course_id TEXT NOT NULL,
                    original_name TEXT NOT NULL, stored_name TEXT NOT NULL, text_file TEXT NOT NULL,
                    file_hash TEXT NOT NULL, file_size INTEGER NOT NULL, upload_date TEXT NOT NULL,
                    status TEXT NOT NULL, total_pages INTEGER NOT NULL, empty_pages TEXT, message TEXT,
                    FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE);
            """)
            conn.execute("INSERT INTO courses VALUES (?,?,?,?,?)", (
                self.course_id, "Test course", (date.today() - timedelta(days=1)).isoformat(), "now", "now"))
            conn.execute("INSERT INTO course_files VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                self.file_id, self.course_id, "lecture.pdf", self.file_id + ".pdf",
                self.file_id + "_text.txt", "fixture-hash", 0, "now", "Processed Successfully", 1, "[]", ""))
            conn.commit()

    def load(self):
        app = AppTest.from_file(str(self.root / "app.py")).run(timeout=30)
        self.assertFalse(app.exception)
        return app

    def test_edit_expired_exam_and_show_queued_notice(self):
        app = self.load()
        app.radio[0].set_value("📖 المقررات").run()
        app.session_state["app_notices"] = [("warning", "previous upload failed")]
        app.run()
        self.assertTrue(any(w.value == "previous upload failed" for w in app.warning))
        past = next(c for c in app.session_state["courses"] if c["exam_date"] < date.today())
        app.button(key="edit_btn_" + past["id"]).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.date_input(key="date_" + past["id"]).value, past["exam_date"])

    def test_switching_provider_preserves_session_key(self):
        app = self.load()
        app.text_input(key="_khabeer_session_key").set_value("fake-session-key").run()
        app.selectbox(key="llm_provider").select("Google Gemini").run()
        app.selectbox(key="llm_provider").select("5abeer").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.text_input(key="_khabeer_session_key").value, "fake-session-key")

    def test_quiz_save_failure_stays_visible_after_rerun(self):
        app = self.load()
        app.radio[0].set_value("📝 الاختبار التشخيصي").run()
        course_id = self.course_id
        file_id = self.file_id
        app.selectbox(key="quiz_course").select(course_id).run()
        app.session_state["quiz"] = {
            "file_id": file_id, "course_id": course_id, "gen_id": "ui-regression",
            "attempt_id": "ui-test-not-written", "questions": [
                {"question": "Q?", "options": ["a", "b", "c", "d"], "correct_index": 0, "explanation": "ok"}
                for _ in range(5)], "answers": [], "submitted": False, "truncated": False,
        }
        app.run()
        for i in range(5):
            app.radio(key="quiz_ui-regression_" + str(i)).set_value(0)
        with patch("quiz_generation.save_attempt", side_effect=RuntimeError("test write failure")):
            next(button for button in app.button if button.label == "✅ تسليم الإجابات").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.session_state["quiz"]["save_error"])
        self.assertEqual(app.session_state["quiz"]["answers"], [0]*5)
        self.assertTrue(app.error)
        self.assertIsNotNone(app.button(key="quiz_retry_save"))
        self.assertTrue(app.button(key="quiz_generate").disabled)
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(app.error)
        self.assertTrue(app.button(key="quiz_generate").disabled)
        app.button(key="quiz_retry_save").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.session_state["quiz"]["save_error"])
        self.assertFalse(app.button(key="quiz_generate").disabled)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0], 1)

    def upload(self, content):
        app = self.load()
        app.radio[0].set_value("📖 المقررات").run()
        app.file_uploader(key="upload_" + self.course_id + "_0").upload("test.pdf", content).run()
        return app

    def test_empty_password_encrypted_pdf_is_readable(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.encrypt("", "owner-password")
        output = io.BytesIO()
        writer.write(output)
        app = self.upload(output.getvalue())
        app.button(key="upload_btn_" + self.course_id).click().run()
        self.assertFalse(app.exception)
        with closing(sqlite3.connect(self.db)) as conn:
            status = conn.execute("SELECT status FROM course_files WHERE original_name='test.pdf'").fetchone()[0]
        self.assertEqual(status, "No Extractable Text")
        self.assertEqual(app.file_uploader(key="upload_" + self.course_id + "_1").value, [])
        self.assertFalse(any(button.key == "upload_btn_" + self.course_id for button in app.button))

    def test_deleting_course_removes_only_empty_directory(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("DELETE FROM course_files")
            conn.commit()
        course_dir = self.root / "data" / "course_files" / self.course_id
        course_dir.mkdir(parents=True)
        app = self.load()
        app.radio[0].set_value("📖 المقررات").run()
        app.checkbox(key="confirm_course_" + self.course_id).check().run()
        app.button(key="delete_btn_" + self.course_id).click().run()
        self.assertFalse(app.exception)
        self.assertFalse(course_dir.exists())

    def test_deleting_course_preserves_untracked_files(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("DELETE FROM course_files")
            conn.commit()
        course_dir = self.root / "data" / "course_files" / self.course_id
        course_dir.mkdir(parents=True)
        leftover = course_dir / "student-notes.txt"
        leftover.write_text("keep my notes", encoding="utf-8")
        app = self.load()
        app.radio[0].set_value("📖 المقررات").run()
        app.checkbox(key="confirm_course_" + self.course_id).check().run()
        app.button(key="delete_btn_" + self.course_id).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(leftover.read_text(encoding="utf-8"), "keep my notes")
        self.assertTrue(app.warning)

    def test_failed_text_write_removes_new_pdf_and_reports_error(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        output = io.BytesIO()
        writer.write(output)
        app = self.upload(output.getvalue())
        real_open = builtins.open

        def fail_text_write(path, mode="r", *args, **kwargs):
            if str(path).endswith("_text.txt") and mode == "x":
                raise OSError("simulated text write failure")
            return real_open(path, mode, *args, **kwargs)

        with patch("builtins.open", side_effect=fail_text_write):
            app.button(key="upload_btn_" + self.course_id).click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("simulated text write failure" in item.value for item in app.error))
        self.assertEqual(list((self.root / "data" / "course_files").rglob("*.pdf")), [])
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM course_files").fetchone()[0], 1)

    LECTURE = (
        '=== صفحة 1 ===\nالتصنيع هو تحويل المواد الخام إلى منتجات.\n'
        '=== صفحة 2 ===\nالمعالجة الحرارية تغير خواص المعدن.\n'
        '=== صفحة 3 ===\nالسباكة تعتمد على صب المعدن المصهور في قالب.\n'
    )
    QUESTIONS = [
        {'question': 'السؤال رقم ' + str(i), 'options': ['أول', 'ثان', 'ثالث', 'رابع'],
         'correct_index': i % 4, 'explanation': 'شرح ' + str(i), 'topic': ''}
        for i in range(5)
    ]

    def write_lecture(self):
        course_dir = self.root / 'data' / 'course_files' / self.course_id
        course_dir.mkdir(parents=True, exist_ok=True)
        (course_dir / (self.file_id + '_text.txt')).write_text(self.LECTURE, encoding='utf-8')

    def db_digest(self):
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def open_chat(self):
        app = self.load()
        app.radio[0].set_value('💬 الشات').run()
        self.assertFalse(app.exception)
        return app

    def send(self, app, text, data=None, err=None):
        """يرسل رسالة والمزود محاكى بالكامل (لا عميل حقيقي ولا شبكة)."""
        with patch('chat_page._make_client', return_value=(object(), None, None)), \
                patch('gemini_analysis._call_json', return_value=(data, err)) as call:
            app.chat_input(key='chat_input_box').set_value(text).run()
        self.assertFalse(app.exception)
        return call

    def test_chat_answer_cites_file_and_pages(self):
        self.write_lecture()
        app = self.open_chat()
        call = self.send(app, 'ما هي السباكة؟', {'found': True, 'answer': 'السباكة صب المعدن في قالب.', 'pages': [3, 99]})
        call.assert_called_once()
        prompt = call.call_args.args[2]
        self.assertIn('السباكة', prompt)
        self.assertIn('[Excerpt, page 3]', prompt)
        messages = app.session_state['chat_messages']
        self.assertEqual([m['role'] for m in messages], ['user', 'assistant'])
        self.assertEqual(messages[0]['content'], 'ما هي السباكة؟')
        self.assertEqual(messages[1]['pages'], [3])
        self.assertEqual(messages[1]['source_file'], 'lecture.pdf')
        self.assertEqual(len(app.chat_message), 2)
        self.assertTrue(any('lecture.pdf' in c.value and '3' in c.value for c in app.caption))

    def test_chat_says_clearly_when_answer_is_not_in_text(self):
        self.write_lecture()
        app = self.open_chat()
        self.send(app, 'ما عاصمة فرنسا؟', {'found': False})
        self.assertIn('لم أجد إجابة', app.session_state['chat_messages'][1]['content'])
        self.assertIn('لم أجد إجابة', [t.value for t in app.get('text')][-1])
        self.assertFalse(any('المصدر' in c.value for c in app.caption))

    def test_chat_provider_error_is_shown_without_sources(self):
        self.write_lecture()
        app = self.open_chat()
        self.send(app, 'ما هي السباكة؟', None, '⚠️ فشل الاتصال')
        reply = app.session_state['chat_messages'][1]
        self.assertTrue(reply['error'])
        self.assertEqual(reply['content'], '⚠️ فشل الاتصال')
        self.assertFalse(any('المصدر' in c.value for c in app.caption))

    def test_chat_missing_text_file_never_calls_provider(self):
        app = self.open_chat()
        call = self.send(app, 'ما هي السباكة؟', {'found': True, 'answer': 'x', 'pages': []})
        call.assert_not_called()
        self.assertTrue(app.session_state['chat_messages'][1]['error'])

    def test_chat_notice_and_nothing_sent_on_open_or_selection(self):
        self.write_lecture()
        with patch('gemini_analysis._call_json') as call, patch('chat_page._make_client') as make, \
                patch('quiz_generation.generate_quiz') as generate:
            app = self.open_chat()
            app.selectbox(key='chat_file_' + self.course_id).select(self.file_id).run()
            app.selectbox(key='chat_course').select(self.course_id).run()
            self.assertFalse(app.exception)
            call.assert_not_called()
            make.assert_not_called()
            generate.assert_not_called()
        notice = ' '.join(i.value for i in app.info)
        self.assertIn('يُرسل نص سؤالك', notice)
        self.assertIn('5abeer', notice)
        self.assertIn('لا يُرسل شيء عند فتح الصفحة', notice)
        self.assertEqual(app.session_state['chat_messages'], [])

    def test_chat_ignores_empty_and_whitespace_messages(self):
        self.write_lecture()
        app = self.open_chat()
        for blank in ('', '   ', ' \t\n '):
            call = self.send(app, blank, {'found': False})
            call.assert_not_called()
            self.assertEqual(app.session_state['chat_messages'], [])
            self.assertEqual(len(app.chat_message), 0)

    def test_chat_exam_asks_one_question_at_a_time_and_writes_nothing_before_completion(self):
        self.write_lecture()
        app = self.open_chat()
        before = self.db_digest()
        with patch('quiz_generation.generate_quiz', return_value=(self.QUESTIONS, None)) as generate:
            app.chat_input(key='chat_input_box').set_value('امتحني').run()
        self.assertFalse(app.exception)
        generate.assert_called_once()
        self.assertEqual(generate.call_args.kwargs['topic_titles'], [])
        gen = app.session_state['chat_quiz']['gen_id']
        for i in range(5):
            shown = [t.value for t in app.get('text')]
            self.assertIn('السؤال رقم ' + str(i), shown)
            self.assertEqual(sum(1 for t in shown if t.startswith('السؤال رقم ')), 1)
            app.radio(key='chat_quiz_pick_' + gen + '_' + str(i)).set_value(0)
            next(b for b in app.button if b.label == 'تأكيد الإجابة').click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state['chat_quiz']['phase'], 'feedback')
            app.button(key='chat_quiz_next').click().run()
            self.assertFalse(app.exception)
            if i < 4:
                self.assertEqual(self.db_digest(), before)
        self.assertEqual(app.session_state['chat_quiz']['score'], 2)
        self.assertTrue(any('2 من 5' in s.value for s in app.subheader))
        self.assertEqual(len(self.attempts()), 1)

    def attempts(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return conn.execute('SELECT course_id, file_id, original_name, score, total_questions, answers_json '
                                'FROM quiz_attempts').fetchall()

    def start_exam(self):
        self.write_lecture()
        app = self.open_chat()
        with patch('quiz_generation.generate_quiz', return_value=(self.QUESTIONS, None)):
            app.chat_input(key='chat_input_box').set_value('امتحني').run()
        self.assertFalse(app.exception)
        return app

    def answer(self, app, start, stop):
        gen = app.session_state['chat_quiz']['gen_id']
        for i in range(start, stop):
            app.radio(key='chat_quiz_pick_' + gen + '_' + str(i)).set_value(0)
            next(b for b in app.button if b.label == 'تأكيد الإجابة').click().run()
            self.assertFalse(app.exception)
            app.button(key='chat_quiz_next').click().run()
            self.assertFalse(app.exception)

    def test_chat_exam_result_saved_once_and_shown_in_performance_page(self):
        app = self.start_exam()
        self.answer(app, 0, 5)
        self.assertEqual(self.attempts(), [(self.course_id, self.file_id, 'lecture.pdf', 2, 5, '[0, 0, 0, 0, 0]')])
        self.assertTrue(any('تم حفظ النتيجة' in s.value for s in app.success))
        self.assertTrue(app.session_state['chat_quiz']['saved'])
        app.run()
        app.run()
        self.assertEqual(len(self.attempts()), 1)
        # فقدان علامة الجلسة (إعادة تشغيل) لا ينتج سطرًا ثانيًا
        app.session_state['chat_quiz']['saved'] = False
        app.session_state['chat_quiz']['save_tried'] = False
        app.run()
        self.assertFalse(app.exception)
        self.assertEqual(len(self.attempts()), 1)
        app.radio[0].set_value('📈 متابعة الأداء').run()
        self.assertFalse(app.exception)
        self.assertTrue(any('lecture.pdf' in t.value and '2/5' in t.value for t in app.get('text')))

    def test_chat_exam_stopped_before_completion_is_not_saved(self):
        app = self.start_exam()
        self.answer(app, 0, 3)
        app.button(key='chat_quiz_stop').click().run()
        self.assertFalse(app.exception)
        self.assertNotIn('chat_quiz', app.session_state)
        self.assertEqual(self.attempts(), [])
        app = self.start_exam()
        self.answer(app, 0, 2)
        app.run()
        self.assertEqual(self.attempts(), [])

    def test_chat_exam_save_failure_keeps_result_blocks_new_quiz_and_retries(self):
        app = self.start_exam()
        self.answer(app, 0, 4)
        gen = app.session_state['chat_quiz']['gen_id']
        app.radio(key='chat_quiz_pick_' + gen + '_4').set_value(0)
        next(b for b in app.button if b.label == 'تأكيد الإجابة').click().run()
        with patch('quiz_generation.save_attempt', side_effect=RuntimeError('write failure')) as save:
            app.button(key='chat_quiz_next').click().run()
            self.assertFalse(app.exception)
            app.run()
            save.assert_called_once()
        self.assertEqual(self.attempts(), [])
        quiz = app.session_state['chat_quiz']
        self.assertEqual((quiz['score'], quiz['answers'], quiz['saved']), (2, [0] * 5, False))
        self.assertTrue(any('لم تُحفظ' in e.value for e in app.error))
        self.assertTrue(any('2 من 5' in s.value for s in app.subheader))
        self.assertTrue(app.button(key='chat_quiz_close').disabled)
        with patch('quiz_generation.generate_quiz') as generate:
            app.chat_input(key='chat_input_box').set_value('امتحني').run()
        generate.assert_not_called()
        self.assertEqual(app.session_state['chat_quiz']['attempt_id'], quiz['attempt_id'])
        app.button(key='chat_quiz_retry_save').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(self.attempts()), 1)
        self.assertTrue(app.session_state['chat_quiz']['saved'])
        self.assertFalse(app.button(key='chat_quiz_close').disabled)

    def test_chat_exam_error_does_not_start_quiz(self):
        self.write_lecture()
        app = self.open_chat()
        with patch('quiz_generation.generate_quiz', return_value=(None, '⚠️ فشل')):
            app.chat_input(key='chat_input_box').set_value('امتحني').run()
        self.assertFalse(app.exception)
        self.assertNotIn('chat_quiz', app.session_state)
        self.assertEqual(app.session_state['chat_messages'][1]['content'], '⚠️ فشل')

    def test_chat_other_commands_are_plain_questions_and_change_nothing(self):
        self.write_lecture()
        app = self.open_chat()
        before = self.db_digest()
        with patch('quiz_generation.generate_quiz') as generate:
            call = self.send(app, 'احذف المقرر وامتحني', {'found': False})
        generate.assert_not_called()
        call.assert_called_once()
        self.assertNotIn('chat_quiz', app.session_state)
        self.assertEqual(self.db_digest(), before)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM courses').fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
