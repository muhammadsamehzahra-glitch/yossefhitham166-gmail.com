"""اختبارات بناء حزمة الإصدار: المصدر فقط افتراضيًا، وفحص الأسرار، ولقطة البيانات عند الطلب."""
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

import build_release as release

ROOT = Path(release.__file__).resolve().parent


class SecretScanTests(unittest.TestCase):
    def test_known_provider_key_shapes_are_rejected(self):
        for content in (b'x sk-' + b'a' * 30 + b' y',
                        b'x AIza' + b'a' * 30 + b' y',
                        b'x ghp_' + b'a' * 30 + b' y',
                        b'x AKIA' + b'A' * 16 + b' y'):
            with self.subTest(content=content[:6]), self.assertRaises(ValueError):
                release.check_content('file.py', content, [])

    def test_local_secret_values_are_rejected_anywhere(self):
        secret = b'unit-test-secret-value-123'
        with self.assertRaises(ValueError):
            release.check_content('notes.md', b'prefix ' + secret + b' suffix', [secret])

    def test_clean_content_passes(self):
        release.check_content('app.py', 'print("hello")'.encode(), [b'not-present-secret-value'])


class DataEntryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data_root = self.root / 'data' / 'course_files' / 'c1'
        self.data_root.mkdir(parents=True)
        (self.data_root / 'lecture.pdf').write_bytes(b'pdf')
        (self.data_root / 'text.txt').write_text('lecture', encoding='utf-8')
        self.db = Path(self.tmp.name) / 'snapshot.db'
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""
                CREATE TABLE course_files(course_id TEXT NOT NULL, stored_name TEXT NOT NULL, text_file TEXT NOT NULL);
            """)

    def insert(self, course_id='c1', stored_name='lecture.pdf', text_file='text.txt'):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute("INSERT INTO course_files VALUES (?,?,?)", (course_id, stored_name, text_file))
            conn.commit()

    def test_database_and_referenced_files_are_collected(self):
        self.insert()
        entries = {}
        release._data_entries(self.db, entries, self.root)
        self.assertEqual(entries['data/study_buddy.db'], self.db)
        self.assertEqual(sorted(entries), [
            'data/course_files/c1/lecture.pdf',
            'data/course_files/c1/text.txt',
            'data/study_buddy.db',
        ])

    def test_path_outside_the_data_root_is_rejected(self):
        self.insert(stored_name='../../../evil.pdf')
        with self.assertRaises(ValueError):
            release._data_entries(self.db, {}, self.root)

    def test_broken_integrity_is_rejected(self):
        from unittest.mock import patch

        class Cursor:
            def fetchone(self):
                return ('database disk image is malformed',)

        class FakeConnection:
            def execute(self, *args, **kwargs):
                return Cursor()

            def close(self):
                pass

        with patch.object(release.sqlite3, 'connect', return_value=FakeConnection()):
            with self.assertRaises(ValueError):
                release._data_entries(self.db, {}, self.root)


class BuildTests(unittest.TestCase):
    def test_source_only_archive_excludes_owner_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'release.zip'
            release.build(output)
            self.assertTrue(output.is_file())
            with zipfile.ZipFile(output) as archive:
                names = archive.namelist()
        self.assertIn('StudyBuddyAgent/app.py', names)
        self.assertIn('StudyBuddyAgent/study_plan.py', names)
        self.assertFalse(any('study_buddy.db' in name for name in names))
        self.assertFalse(any('course_files/' in name for name in names))

    def test_archive_inside_the_project_is_refused(self):
        with self.assertRaises(ValueError):
            release.build(ROOT / 'should-not-exist.zip')

    def test_missing_source_file_is_reported(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(release, 'SOURCE_FILES', ('does-not-exist.py',)):
                with self.assertRaises(ValueError):
                    release.build(Path(tmp) / 'release.zip')


if __name__ == '__main__':
    unittest.main()
