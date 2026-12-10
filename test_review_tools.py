import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import quiz_generation as qg
import review_tools as review
import test_ui


def sample_questions():
    return [{"question": f"Question {i}?", "options": ["Correct", "Wrong", "Other", "Last"],
             "correct_index": 0, "explanation": "The source explains this answer.", "topic": "Manufacturing"}
            for i in range(5)]


class ReviewStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "review.db"
        with closing(self.connect()) as conn:
            conn.executescript("""
                CREATE TABLE courses(id TEXT PRIMARY KEY);
                CREATE TABLE course_files(file_id TEXT PRIMARY KEY,course_id TEXT REFERENCES courses(id),original_name TEXT);
                INSERT INTO courses VALUES ('c');
                INSERT INTO course_files VALUES ('f','c','lecture.pdf');
            """)
        qg.ensure_quiz_table(self.connect)
        review.ensure_review_tables(self.connect)

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def seed(self):
        review.save_items(self.connect, "c", "f", review.question_items(sample_questions()))
        return review.load_items(self.connect, "f", "practice")

    def test_source_cards_use_only_real_page_excerpts(self):
        analysis = {"summary": "Saved summary", "topics": [{"title": "Topic", "pages": [2, 900]}]}
        cards = review.make_source_cards("=== صفحة 1 ===\nFirst text\n=== صفحة 2 ===\nSecond text", analysis)
        self.assertEqual(len(cards), 2)
        self.assertEqual(cards[1]["pages"], [2])
        self.assertIn("Second text", cards[1]["answer"])
        self.assertNotIn("First text", cards[1]["answer"])

    def test_page_cards_cover_start_and_end_without_model(self):
        text = "\n".join(f"=== صفحة {i} ===\nContent {i}" for i in range(1, 81))
        with patch("gemini_analysis._call_json", side_effect=AssertionError("Unexpected API call")):
            cards = review.make_source_cards(text)
        self.assertEqual(len(cards), 40)
        self.assertEqual(cards[0]["pages"], [1])
        self.assertEqual(cards[-1]["pages"], [80])
        self.assertEqual(review.make_source_cards("  "), [])

    def test_item_import_is_idempotent_and_keeps_progress(self):
        items = self.seed()
        event = {"event_id": "event", "item_id": items[0]["item_id"], "mode": "cards", "outcome": True}
        review.save_event(self.connect, event)
        added = review.save_items(self.connect, "c", "f", review.question_items(sample_questions(), "Different source"))
        self.assertEqual(added, 0)
        self.assertEqual(review.load_items(self.connect, "f", "cards")[0]["last_outcome"], 1)

    def test_card_and_practice_progress_are_independent_and_durable(self):
        item = self.seed()[0]
        review.save_event(self.connect, {"event_id": "card", "item_id": item["item_id"], "mode": "cards", "outcome": True})
        review.save_event(self.connect, {"event_id": "wrong", "item_id": item["item_id"], "mode": "practice", "outcome": False, "answer_index": 1})
        self.assertEqual(review.load_items(self.connect, "f", "cards")[0]["last_outcome"], 1)
        self.assertEqual(review.load_items(self.connect, "f", "practice")[0]["last_outcome"], 0)
        event = {"event_id": "right", "item_id": item["item_id"], "mode": "practice", "outcome": True, "answer_index": 0}
        review.save_event(self.connect, event)
        review.save_event(self.connect, event)
        current = review.load_items(self.connect, "f", "practice")[0]
        self.assertEqual((current["attempts"], current["correct_count"], current["last_outcome"]), (2, 1, 1))

    def test_invalid_answer_or_claimed_grade_is_rejected(self):
        item = self.seed()[0]
        for index, outcome in ((True, True), (4, False), (None, False), (1, True)):
            with self.subTest(index=index), self.assertRaises(ValueError):
                review.save_event(self.connect, {"event_id": "bad", "item_id": item["item_id"], "mode": "practice",
                                                 "answer_index": index, "outcome": outcome})
        self.assertEqual(review.load_items(self.connect, "f", "practice")[0]["attempts"], 0)

    def test_lecture_delete_removes_review_but_preserves_diagnostic_attempt(self):
        item = self.seed()[0]
        review.save_event(self.connect, {"event_id": "card", "item_id": item["item_id"], "mode": "cards", "outcome": True})
        qg.save_attempt(self.connect, "c", "f", {"attempt_id": "diagnostic", "questions": sample_questions(), "answers": [0] * 5})
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM course_files WHERE file_id='f'")
            conn.commit()
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM review_items").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0], 0)
            self.assertIsNone(conn.execute("SELECT file_id FROM quiz_attempts").fetchone()[0])
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_quiz_import_uses_saved_questions_without_api(self):
        qg.save_attempt(self.connect, "c", "f", {"attempt_id": "diagnostic", "questions": sample_questions(), "answers": [0] * 5})
        with patch("gemini_analysis._call_json", side_effect=AssertionError("Unexpected API call")):
            imported = review.import_quiz_items(self.connect, "f")
        self.assertEqual(len(imported), 5)
        self.assertEqual(imported[0]["answer"], "Correct")

    def test_cannot_attach_review_items_to_another_course(self):
        with self.assertRaises(ValueError):
            review.save_items(self.connect, "other", "f", review.question_items(sample_questions()))

    def test_corrupt_card_is_skipped_and_the_rest_stay_loadable(self):
        cards = review.make_source_cards("=== صفحة 1 ===\nFirst card.\n=== صفحة 2 ===\nSecond card.")
        review.save_items(self.connect, "c", "f", cards)
        items = review.load_items(self.connect, "f", "cards")
        self.assertEqual(len(items), 2)
        with closing(self.connect()) as conn:
            conn.execute("UPDATE review_items SET options_json='{not json' WHERE item_id=?", (items[0]["item_id"],))
            conn.commit()
        remaining = review.load_items(self.connect, "f", "cards")
        self.assertEqual([item["item_id"] for item in remaining], [items[1]["item_id"]])

    def test_course_review_summary_counts_cards_and_latest_rating(self):
        cards = review.make_source_cards("=== صفحة 1 ===\nFirst card.\n=== صفحة 2 ===\nSecond card.")
        review.save_items(self.connect, "c", "f", cards)
        items = review.load_items(self.connect, "f", "cards")
        review.save_event(self.connect, {"event_id": "e1", "item_id": items[0]["item_id"],
                                         "mode": "cards", "outcome": False})
        review.save_event(self.connect, {"event_id": "e2", "item_id": items[1]["item_id"],
                                         "mode": "cards", "outcome": True})
        with closing(self.connect()) as conn:
            conn.execute("UPDATE review_events SET reviewed_at='2026-12-09T10:00:00' WHERE event_id='e1'")
            conn.execute("UPDATE review_events SET reviewed_at='2026-12-09T11:00:00' WHERE event_id='e2'")
            conn.commit()
        summary = review.course_review_summary(self.connect)
        self.assertEqual(summary["c"]["cards_total"], 2)
        self.assertEqual(summary["c"]["cards_mastered"], 1)
        self.assertEqual(summary["c"]["cards_needs_review"], 1)
        self.assertIsNotNone(summary["c"]["last_reviewed_at"])
        self.assertEqual(summary["c"]["last_outcome"], 1)


class ReviewUITests(unittest.TestCase):
    course_id = test_ui.AppRegressionTests.course_id
    file_id = test_ui.AppRegressionTests.file_id
    LECTURE = test_ui.AppRegressionTests.LECTURE
    load = test_ui.AppRegressionTests.load

    def setUp(self):
        test_ui.AppRegressionTests.setUp(self)
        directory = self.root / "data" / "course_files" / self.course_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / (self.file_id + "_text.txt")).write_text("=== صفحة 1 ===\nManufacturing transforms raw materials into products.", encoding="utf-8")

    def connect(self):
        conn = sqlite3.connect(self.db)
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def open_review(self):
        app = self.load()
        app.radio[0].set_value("🧰 أدوات المراجعة").run()
        self.assertFalse(app.exception)
        return app

    def seed_questions(self):
        app = self.open_review()
        review.save_items(self.connect, self.course_id, self.file_id, review.question_items(sample_questions()))
        app.run()
        app.segmented_control(key="review_mode").set_value(review.PRACTICE).run()
        return app

    def test_prepare_reveal_rate_and_restore_cards_without_api(self):
        app = self.open_review()
        with patch("gemini_analysis._call_json", side_effect=AssertionError("Unexpected API call")):
            app.button(key="review_prepare").click().run()
        self.assertFalse(app.exception)
        item = review.load_items(self.connect, self.file_id, "cards")[0]
        self.assertFalse(any("Manufacturing transforms" in text.value for text in app.text))
        app.checkbox(key="review_reveal_" + item["item_id"]).check().run()
        self.assertTrue(any("Manufacturing transforms" in text.value for text in app.text))
        app.button(key="review_rate_True").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(review.load_items(self.connect, self.file_id, "cards")[0]["last_outcome"], 1)
        app = self.open_review()
        app.checkbox(key="review_weak_" + self.file_id + "cards").check().run()
        self.assertTrue(any("أكملت" in text.value for text in app.success))

    def test_practice_grading_retry_and_no_diagnostic_score_pollution(self):
        app = self.seed_questions()
        item = review.load_items(self.connect, self.file_id, "practice")[0]
        app.radio(key=f"review_pick_{item['item_id']}_0").set_value(1)
        next(button for button in app.button if button.label == "تحقق من الإجابة").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("غير صحيحة" in error.value for error in app.error))
        self.assertTrue(any("The source explains" in text.value for text in app.text))
        app.run()
        self.assertEqual(review.load_items(self.connect, self.file_id, "practice")[0]["attempts"], 1)
        app.button(key="review_again").click().run()
        app.radio(key=f"review_pick_{item['item_id']}_1").set_value(0)
        next(button for button in app.button if button.label == "تحقق من الإجابة").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(review.load_items(self.connect, self.file_id, "practice")[0]["last_outcome"], 1)
        with closing(self.connect()) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0], 0)

    def test_practice_requires_selection_before_grading(self):
        app = self.seed_questions()
        next(button for button in app.button if button.label == "تحقق من الإجابة").click().run()
        self.assertTrue(app.warning)
        self.assertEqual(review.load_items(self.connect, self.file_id, "practice")[0]["attempts"], 0)

    def test_failed_progress_save_preserves_answer_and_retry_is_safe(self):
        app = self.seed_questions()
        item = review.load_items(self.connect, self.file_id, "practice")[0]
        app.radio(key=f"review_pick_{item['item_id']}_0").set_value(0)
        with patch("review_tools.save_event", side_effect=sqlite3.OperationalError("locked")):
            next(button for button in app.button if button.label == "تحقق من الإجابة").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["review_pending_write"]["event"]["answer_index"], 0)
        self.assertTrue(app.error)
        app.button(key="review_retry_write").click().run()
        self.assertFalse(app.exception)
        self.assertNotIn("review_pending_write", app.session_state)
        self.assertEqual(review.load_items(self.connect, self.file_id, "practice")[0]["attempts"], 1)

    def test_generated_questions_are_saved_once_and_failure_preserves_bank(self):
        app = self.open_review()
        with patch("quiz_generation.generate_quiz", return_value=(sample_questions(), None)) as generate:
            app.button(key="review_generate").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(generate.call_count, 1)
        self.assertIn("Manufacturing transforms", generate.call_args.args[0])
        self.assertEqual(len(review.load_items(self.connect, self.file_id, "practice")), 5)

    def test_generated_bank_save_retry_does_not_call_model_again(self):
        app = self.open_review()
        with patch("quiz_generation.generate_quiz", return_value=(sample_questions(), None)) as generate:
            with patch("review_tools.save_items", side_effect=sqlite3.OperationalError("locked")):
                app.button(key="review_generate").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.session_state["review_pending_write"]["items"]), 5)
            app.button(key="review_retry_write").click().run()
            self.assertEqual(generate.call_count, 1)
        self.assertFalse(app.exception)
        self.assertEqual(len(review.load_items(self.connect, self.file_id, "practice")), 5)
        with patch("quiz_generation.generate_quiz", return_value=(None, "Temporary provider restriction")):
            app.button(key="review_generate").click().run()
        self.assertTrue(any("Temporary provider restriction" in error.value for error in app.error))
        self.assertEqual(len(review.load_items(self.connect, self.file_id, "practice")), 5)

    def test_weak_only_filter_keeps_correct_feedback_and_next_does_not_skip(self):
        app = self.seed_questions()
        items = review.load_items(self.connect, self.file_id, "practice")
        app.checkbox(key="review_weak_" + self.file_id + "practice").check().run()
        app.radio(key=f"review_pick_{items[0]['item_id']}_0").set_value(0)
        next(button for button in app.button if button.label == "تحقق من الإجابة").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("إجابة صحيحة" in item.value for item in app.success))
        self.assertTrue(any("The source explains" in text.value for text in app.text))
        self.assertTrue(any(text.value.startswith("1 من 5") for text in app.text))
        app.button(key="review_next").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(text.value.startswith("1 من 4") for text in app.text))
        self.assertTrue(any(text.value == "Question 1?" for text in app.text))
        self.assertFalse(any(text.value == "Question 0?" for text in app.text))

    def test_generation_ignores_topics_without_title(self):
        app = self.open_review()
        analysis = {"summary": "Saved", "topics": [{"pages": [1]}, "bad", {"title": "Real topic", "pages": [1]}]}
        with patch("gemini_analysis.load_analysis", return_value=analysis):
            with patch("quiz_generation.generate_quiz", return_value=(sample_questions(), None)) as generate:
                app.button(key="review_generate").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(generate.call_args.kwargs["topic_titles"], ["Real topic"])

    def test_mode_selection_cannot_be_cleared(self):
        app = self.seed_questions()
        app.segmented_control(key="review_mode").set_value(None).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.segmented_control(key="review_mode").value, review.PRACTICE)
        self.assertTrue(any(button.label == "تحقق من الإجابة" for button in app.button))

    def test_empty_course_and_image_only_lecture_have_helpful_states(self):
        with closing(self.connect()) as conn:
            conn.execute("UPDATE course_files SET status='No Extractable Text'")
            conn.commit()
        app = self.open_review()
        self.assertTrue(any("OCR" in item.value for item in app.info))
        with closing(self.connect()) as conn:
            conn.execute("DELETE FROM courses")
            conn.commit()
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any("أضف مقررًا" in item.value for item in app.info))


if __name__ == "__main__":
    unittest.main()
