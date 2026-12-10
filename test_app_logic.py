"""اختبارات المساعدات النقية المشتركة: لا Streamlit ولا قاعدة بيانات ولا شبكة."""
import os
import tempfile
import unittest
import uuid
from datetime import date
from pathlib import Path

import app_logic as logic


class QuoteKeyTests(unittest.TestCase):
    def test_diacritics_tatweel_and_spacing_are_presentation_only(self):
        self.assertEqual(logic.normalize_quote_key('  المَـعَالَجَة   الحرارية '),
                         'المعالجة الحرارية')

    def test_word_choice_and_order_must_match(self):
        self.assertNotEqual(logic.normalize_quote_key('المعالجة الحرارية تغير المعدن'),
                            logic.normalize_quote_key('المعالجة الحرارية تغير خواص المعدن'))

    def test_empty_and_none_are_empty(self):
        self.assertEqual(logic.normalize_quote_key(None), '')
        self.assertEqual(logic.normalize_quote_key('  \n '), '')


class IdTests(unittest.TestCase):
    def test_uuids_are_the_only_safe_ids(self):
        valid = str(uuid.uuid4())
        self.assertTrue(logic.is_uuid(valid))
        for bad in ('', 'not-a-uuid', None, 3, '../../etc/passwd'):
            self.assertFalse(logic.is_uuid(bad), bad)


class SafePathTests(unittest.TestCase):
    def test_paths_inside_the_base_are_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'courses'
            base.mkdir()
            self.assertTrue(logic.is_safe_path(base, base / 'c1' / 'text.txt'))

    def test_traversal_and_outside_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'courses'
            base.mkdir()
            outside = Path(tmp) / 'elsewhere' / 'text.txt'
            self.assertFalse(logic.is_safe_path(base, outside))
            self.assertFalse(logic.is_safe_path(base, base / '..' / 'elsewhere' / 'text.txt'))

    def test_bad_values_are_rejected_not_raised(self):
        for bad in (None, 3, object()):
            self.assertFalse(logic.is_safe_path(bad, 'x'), bad)
            self.assertFalse(logic.is_safe_path('.', bad), bad)

    def test_bidi_isolation_wraps_text_once(self):
        wrapped = logic.isolate_bidi('lecture.pdf')
        self.assertTrue(wrapped.startswith('\u2068') and wrapped.endswith('\u2069'))
        self.assertEqual(wrapped.count('\u2068'), 1)
        self.assertIn('lecture.pdf', wrapped)


class CourseRowTests(unittest.TestCase):
    def test_valid_rows_are_converted_and_bad_dates_are_reported(self):
        rows = [
            {'id': 'ok', 'name': 'Physics', 'exam_date': '2026-12-20',
             'created_at': 'now', 'updated_at': 'now'},
            {'id': 'bad', 'name': 'Broken', 'exam_date': 'not-a-date',
             'created_at': 'now', 'updated_at': 'now'},
            {'id': 'none', 'name': 'Missing', 'exam_date': None,
             'created_at': 'now', 'updated_at': 'now'},
        ]
        courses, corrupt = logic.parse_course_rows(rows)
        self.assertEqual([c['id'] for c in courses], ['ok'])
        self.assertEqual(courses[0]['exam_date'], date(2026, 12, 20))
        self.assertEqual([c['id'] for c in corrupt], ['bad', 'none'])

    def test_exam_date_minimum_allows_editing_past_dates(self):
        self.assertEqual(logic.exam_date_minimum(date(2026, 1, 1), date(2026, 6, 1)),
                         date(2026, 1, 1))
        self.assertEqual(logic.exam_date_minimum(date(2026, 9, 1), date(2026, 6, 1)),
                         date(2026, 6, 1))


class MissingLectureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.course_dir = self.root / 'course-1'
        self.course_dir.mkdir()

    def row(self, file_id, text_file='text.txt', status=logic.STATUS_PROCESSED, course_id='course-1'):
        return {'file_id': file_id, 'course_id': course_id, 'text_file': text_file, 'status': status}

    def test_existing_text_is_kept_and_missing_text_is_flagged(self):
        (self.course_dir / 'text.txt').write_text('lecture', encoding='utf-8')
        missing = logic.missing_lecture_files(
            [self.row('present'), self.row('absent', 'gone.txt')], str(self.root))
        self.assertEqual(missing, ['absent'])

    def test_pdf_loss_alone_is_tolerated(self):
        # Only the extracted text matters; every feature reads it, not the original PDF.
        (self.course_dir / 'text.txt').write_text('lecture', encoding='utf-8')
        self.assertEqual(logic.missing_lecture_files([self.row('f')], str(self.root)), [])

    def test_rows_already_marked_missing_are_not_rewritten(self):
        self.assertEqual(logic.missing_lecture_files(
            [self.row('f', status=logic.STATUS_MISSING)], str(self.root)), [])

    def test_unsafe_paths_count_as_missing(self):
        os.makedirs(self.root / 'other', exist_ok=True)
        (self.root / 'other' / 'evil.txt').write_text('x', encoding='utf-8')
        missing = logic.missing_lecture_files(
            [self.row('escape', '../../other/evil.txt'), self.row('bad-course', course_id='..')],
            str(self.root))
        self.assertEqual(missing, ['escape', 'bad-course'])


if __name__ == '__main__':
    unittest.main()
