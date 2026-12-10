"""Shared helpers with no Streamlit imports, so they can be unit-tested directly."""
import os
import unicodedata
import uuid
from datetime import date, datetime

STATUS_PROCESSED = "Processed Successfully"
STATUS_MISSING = "Missing File"
MISSING_FILE_MESSAGE = "ملف PDF أو النص المستخرج غير موجود على القرص. احذف السجل وأعد رفع المحاضرة."


def exam_date_minimum(exam_date: date, today: date) -> date:
    """Allow editing legacy past exam dates without violating date_input bounds."""
    return min(exam_date, today)


def is_uuid(value):
    """Course and file ids are UUIDs; anything else cannot name a stored artifact safely."""
    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def is_safe_path(basedir, path):
    """True only when path resolves inside basedir (blocks traversal and cross-drive paths)."""
    try:
        real_basedir = os.path.realpath(basedir)
        real_path = os.path.realpath(path)
        return os.path.commonpath([real_basedir, real_path]) == real_basedir
    except (ValueError, TypeError):
        return False


def isolate_bidi(text):
    """Wrap mixed Arabic/Latin text in first-strong isolate marks so widgets keep its direction."""
    return "\u2068" + str(text) + "\u2069"


def normalize_quote_key(text):
    """Normalize a verbatim quote for containment checks without accepting a paraphrase.

    Only presentation differences are removed: compatibility forms, tatweel, vowel marks,
    and whitespace runs. Word choice and order must still match the source exactly.
    """
    text = unicodedata.normalize('NFKC', text or '').replace(chr(0x0640), '')
    text = ''.join(c for c in text if unicodedata.category(c) != 'Mn')
    return ' '.join(text.split())


def parse_course_rows(rows):
    """Split rows into usable courses and unreadable ones instead of hiding the whole list."""
    courses, corrupt = [], []
    for row in rows:
        try:
            exam_date = datetime.strptime(row['exam_date'], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            corrupt.append({'id': row['id'], 'name': row['name']})
            continue
        courses.append({
            'id': row['id'],
            'name': row['name'],
            'exam_date': exam_date,
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        })
    return courses, corrupt


def missing_lecture_files(rows, course_root, exists=os.path.exists):
    """Rows whose extracted text vanished from disk; the text is what chat, quizzes and cards read.

    A missing PDF alone is tolerated because every feature reads the saved text.
    """
    missing = []
    for row in rows:
        if row["status"] == STATUS_MISSING:
            continue
        course_dir = os.path.join(course_root, row["course_id"])
        text_path = os.path.join(course_dir, row["text_file"])
        if not is_safe_path(course_root, course_dir) or not is_safe_path(course_dir, text_path):
            missing.append(row["file_id"])
        elif not exists(text_path):
            missing.append(row["file_id"])
    return missing
