import streamlit as st
from datetime import date, datetime
import html
import json
import os
import uuid
import shutil
import hashlib
import gemini_analysis
import quiz_generation
import review_tools
import chat_page
import study_plan
from app_logic import (
    MISSING_FILE_MESSAGE,
    STATUS_MISSING,
    STATUS_PROCESSED,
    exam_date_minimum,
    isolate_bidi,
    is_safe_path,
    is_uuid,
    missing_lecture_files,
    parse_course_rows,
)
import sqlite3
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError, PdfStreamError

# ---------- إعداد الصفحة ----------
st.set_page_config(
    page_title="Study Buddy",
    page_icon="📒",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# واجهة دفتر داكنة مستوحاة من NotebookLM ومهيأة للمذاكرة بالعربية.
st.markdown(
    """
    <style>
    html, body, [data-testid="stAppViewContainer"] {
        direction: rtl;
        text-align: right;
    }
    .stApp {
        background: #0d0f10;
        color: #f2f4f5;
        font-family: "Segoe UI", Tahoma, Arial, sans-serif;
    }
    .stApp, .stApp p, .stApp h1, .stApp h2, .stApp h3,
    .stApp button, .stApp input, .stApp textarea, .stApp select,
    .stApp label, .stApp [data-testid="stMarkdownContainer"] {
        font-family: "Segoe UI", Tahoma, Arial, sans-serif !important;
    }
    header[data-testid="stHeader"], [data-testid="stToolbar"], #MainMenu, footer {
        display: none;
    }
    [data-testid="stSidebar"] {
        display: none;
    }
    [data-testid="stMain"] {
        background: #0d0f10;
    }
    [data-testid="stMainBlockContainer"] {
        background: transparent;
        border: 0;
        border-radius: 0;
        padding: 0.4rem 1rem 1.4rem;
        max-width: none;
    }
    h1, h2, h3, [data-testid="stHeading"] {
        text-align: right;
        color: #f2f4f5;
        font-weight: 500;
        letter-spacing: 0;
    }
    .st-key-app_topbar {
        border-bottom: 1px solid #292c2e;
        padding: 0.35rem 0 0.7rem;
        margin-bottom: 1.15rem;
    }
    .st-key-app_topbar [data-testid="stHorizontalBlock"] {
        direction: ltr;
        align-items: center;
    }
    .app-brand {
        display: flex;
        align-items: center;
        gap: 0.7rem;
        min-height: 3.2rem;
        direction: ltr;
    }
    .app-brand-mark {
        display: inline-grid;
        place-items: center;
        width: 2.6rem;
        height: 2.6rem;
        border-radius: 0.9rem;
        color: #63bce7;
        background: #172832;
        font-size: 1.55rem;
        font-weight: 700;
    }
    .app-brand-title {
        color: #f2f4f5;
        font-size: 1.2rem;
        font-weight: 650;
        line-height: 1.25;
    }
    .app-brand-caption {
        color: #92999d;
        font-size: 0.78rem;
        margin-top: 0.15rem;
    }
    .st-key-app_topbar .stButton > button,
    .st-key-app_topbar [data-testid="stPopoverButton"] {
        min-height: 2.7rem;
        border: 1px solid #34383b;
        border-radius: 999px;
        background: #1b1e20;
        color: #edf0f2;
        white-space: nowrap;
    }
    .st-key-app_topbar [data-testid="stPopoverButton"]:hover {
        background: #292d30;
        border-color: #62b8e8;
        color: #ffffff;
    }
    .st-key-notebook_workspace [data-testid="stHorizontalBlock"] {
        direction: ltr;
        align-items: stretch;
        gap: 0.85rem;
    }
    .st-key-notebook_workspace > [data-testid="stLayoutWrapper"]
    > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
        direction: rtl;
        background: #1d1f20;
        border: 1px solid #282b2d;
        border-radius: 2rem;
        padding: 1rem 1.05rem;
        min-height: calc(100vh - 10rem);
    }
    .st-key-notebook_workspace [data-testid="stMarkdown"] p,
    .st-key-notebook_workspace label,
    .st-key-notebook_workspace [data-testid="stCaptionContainer"] {
        color: #b2b8bc;
    }
    .st-key-notebook_workspace .stButton > button,
    .st-key-home_prompt_form .stFormSubmitButton > button {
        min-height: 2.8rem;
        border: 1px solid #34383b;
        border-radius: 999px;
        background: #17191a;
        color: #f2f4f5;
        transition: background-color 120ms ease, border-color 120ms ease;
    }
    .st-key-notebook_workspace .stButton > button:hover,
    .st-key-home_prompt_form .stFormSubmitButton > button:hover {
        background: #292d30;
        border-color: #62b8e8;
        color: #ffffff;
    }
    .stApp [data-testid="stTextInput"] input,
    .st-key-app_topbar [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
        background: #17191a;
        color: #f2f4f5;
        border-color: #373b3e;
        border-radius: 1rem;
    }
    .stApp [data-testid="stTextInput"] input::placeholder {
        color: #92999d;
        opacity: 1;
    }
    .st-key-app_topbar [data-testid="stPopoverBody"],
    [data-testid="stPopoverBody"] {
        background: #1d1f20;
        border: 1px solid #34383b;
        border-radius: 1.25rem;
        color: #e8edef;
    }
    [data-testid="stPopoverBody"] label,
    [data-testid="stPopoverBody"] [data-testid="stMarkdownContainer"] {
        color: #e8edef;
    }
    [data-testid="stChatMessage"] {
        background: #17191a;
        border: 1px solid #34383b;
        border-radius: 1.25rem;
    }
    [data-testid="stAlert"] {
        background: #202528;
        color: #e8edef;
        border: 1px solid #3b4549;
        border-radius: 1rem;
    }
    [data-testid="stAlertContainer"] {
        background: #202528;
        color: #e8edef;
    }
    .welcome-mark {
        margin-top: 5vh;
        font-size: 2.5rem;
        line-height: 1;
    }
    .welcome-title {
        margin: 1.3rem 0 0.8rem;
        color: #f3f4f5;
        font-size: clamp(2rem, 3.1vw, 3rem);
        font-weight: 400;
        letter-spacing: -0.035em;
        line-height: 1.25;
    }
    .welcome-copy {
        max-width: 52rem;
        color: #d5d8da;
        font-size: 1.08rem;
        line-height: 1.8;
    }
    .welcome-question {
        margin-top: 1.45rem;
        color: #f0f2f3;
        font-size: 1.05rem;
        font-weight: 600;
    }
    .studio-tip {
        background: #2a2f3d;
        border: 1px solid #353d51;
        border-radius: 1.35rem;
        color: #f1f3f4;
        line-height: 1.55;
        padding: 1rem 1.1rem;
        margin: 0.4rem 0 0.9rem;
    }
    .source-empty {
        color: #92999d;
        padding: 20vh 0.2rem 0;
        text-align: center;
        line-height: 1.8;
    }
    .source-empty-icon {
        color: #9ca4a8;
        font-size: 2.35rem;
        line-height: 1.2;
    }
    .studio-empty {
        color: #92999d;
        margin-top: 19vh;
        text-align: center;
        line-height: 1.8;
    }
    .st-key-home_prompt_composer {
        background: #1c1f20;
        border: 1px solid #2a2e30;
        border-radius: 2.4rem;
        padding: 0.65rem 0.85rem 0.1rem;
        margin-top: 25vh;
    }
    .st-key-home_prompt_composer [data-testid="stTextInput"] input {
        background: transparent;
        border: 0;
        color: #f2f4f5;
    }
    .st-key-home_prompt_composer .stFormSubmitButton > button {
        min-width: 3rem;
        min-height: 3rem;
        padding: 0;
        background: #292d30;
    }
    @media (max-width: 900px) {
        .st-key-notebook_workspace [data-testid="stHorizontalBlock"] {
            flex-wrap: wrap;
        }
        .st-key-notebook_workspace > [data-testid="stLayoutWrapper"]
        > [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            min-width: 100%;
            min-height: auto;
        }
        .welcome-mark { margin-top: 1rem; }
        .source-empty, .studio-empty { padding-top: 1.5rem; margin-top: 0; }
        .st-key-home_prompt_composer { margin-top: 2rem; }
    }
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after { transition-duration: 0.01ms !important; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------- إعدادات المسارات ----------
PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PROJECT_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "study_buddy.db")
COURSE_FILES_DIR = os.path.join(DATA_DIR, "course_files")


# ---------- دوال قاعدة البيانات ----------
def get_db_connection():
    """الحصول على اتصال بقاعدة البيانات"""
    if not os.path.exists(DATA_DIR):
        os.makedirs(DATA_DIR)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # للحصول على النتائج كـ dict
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def queue_notice(kind, message):
    st.session_state.setdefault("app_notices", []).append((kind, message))


def render_notices():
    for kind, message in st.session_state.pop("app_notices", []):
        getattr(st, kind)(message)


def navigate_to(page, session_values=None):
    """Sidebar navigation from a button callback; widget state must change before the radio renders."""
    for key, value in (session_values or {}).items():
        st.session_state[key] = value
    st.session_state['nav_page'] = page


def submit_home_prompt():
    """Route the home composer through the normal, source-grounded chat page."""
    prompt = st.session_state.get("home_prompt", "").strip()
    if not prompt:
        return
    if not st.session_state.get("home_has_ready_source", False):
        queue_notice(
            "info",
            "أضف مقررًا وارفع محاضرة فيها نص مستخرج قبل ما تبدأ الشات.",
        )
        st.session_state["nav_page"] = PAGES[1]
        return
    # chat_page sends home_chat_prompt as soon as a lecture is on screen.
    # Hold the text aside until the student confirms that exact lecture.
    st.session_state.pop("home_chat_prompt", None)
    st.session_state["home_chat_pending"] = prompt
    st.session_state["nav_page"] = PAGES[6]


def confirm_pending_home_question():
    """Arm one send of the pending home question to the lecture currently shown."""
    pending = str(st.session_state.get("home_chat_pending") or "").strip()
    course_id = st.session_state.get("chat_course")
    file_key = "chat_file_" + str(course_id) if course_id else ""
    file_id = st.session_state.get(file_key) if file_key else None
    if not pending or not course_id or not file_id:
        return
    # Pin the selection the student is looking at before the chat page reads it.
    st.session_state["chat_course"] = course_id
    st.session_state[file_key] = file_id
    st.session_state["home_chat_prompt"] = pending
    st.session_state.pop("home_chat_pending", None)


def cancel_pending_home_question():
    """Drop the pending home question so a later selection cannot send it."""
    st.session_state.pop("home_chat_pending", None)
    st.session_state.pop("home_chat_prompt", None)


def selected_chat_target():
    """Return the lecture currently shown, or None when no ready lecture is selected."""
    course_id = st.session_state.get("chat_course")
    courses = st.session_state.get("courses") or []
    course = next((item for item in courses if item.get("id") == course_id), None)
    if course is None:
        return None
    file_id = st.session_state.get("chat_file_" + str(course_id))
    if not file_id:
        return None
    files, bad = load_course_files_metadata(course_id)
    if bad or not files:
        return None
    record = next(
        (
            item for item in files
            if item.get("file_id") == file_id and item.get("status") == STATUS_PROCESSED
        ),
        None,
    )
    if record is None:
        return None
    return course_id, file_id, str(course.get("name") or ""), str(record.get("original_name") or "")


def render_pending_home_question():
    """Ask the student to confirm the visible lecture before the home question is sent."""
    pending = str(st.session_state.get("home_chat_pending") or "").strip()
    if not pending:
        return
    st.info(
        "سؤالك من الصفحة الرئيسية لم يُرسل بعد. راجع المقرر والمحاضرة المختارين أعلاه، "
        "ثم أكّد الإرسال إلى هذه المحاضرة فقط."
    )
    st.text(pending)
    target = selected_chat_target()
    if target is None:
        st.caption("اختر مقررًا فيه محاضرة بنص مستخرج. تغيير الاختيار لا يُرسل السؤال.")
        st.button("إلغاء السؤال", key="home_chat_cancel", on_click=cancel_pending_home_question)
        return
    _course_id, _file_id, course_name, lecture_name = target
    st.caption("سيُرسل إلى: " + isolate_bidi(course_name + " — " + lecture_name))
    confirm_col, cancel_col = st.columns(2)
    with confirm_col:
        st.button(
            "إرسال إلى هذه المحاضرة",
            key="home_chat_confirm",
            on_click=confirm_pending_home_question,
        )
    with cancel_col:
        st.button("إلغاء السؤال", key="home_chat_cancel", on_click=cancel_pending_home_question)


def open_chat_page():
    chat_page.show_chat_page(
        st.session_state.courses,
        load_course_files_metadata,
        get_course_files_dir,
        is_safe_path,
        get_db_connection,
        gemini_analysis.load_analysis,
    )
    # The chat page consumes home_chat_prompt only after a ready lecture is shown.
    # If the key is still set, that send did not happen; disarm it so a later
    # course or lecture change cannot fire the old question.
    unsent = st.session_state.pop("home_chat_prompt", None)
    if unsent and str(unsent).strip() and not str(st.session_state.get("home_chat_pending") or "").strip():
        st.session_state["home_chat_pending"] = str(unsent).strip()
    render_pending_home_question()


def initialize_database():
    """تهيئة قاعدة البيانات والجداول"""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # جدول المقررات
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS courses (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                exam_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        ''')

        # جدول ملفات PDF
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS course_files (
                file_id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                text_file TEXT NOT NULL,
                file_hash TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                upload_date TEXT NOT NULL,
                status TEXT NOT NULL,
                total_pages INTEGER NOT NULL,
                empty_pages TEXT,
                message TEXT,
                FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
            )
        ''')

        # فهارس
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_course_files_course_id ON course_files(course_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_course_files_file_hash ON course_files(file_hash)')

        conn.commit()
    finally:
        conn.close()


# ---------- دوال إدارة المقررات ----------
def load_courses():
    """Load courses. A single unreadable row is skipped and reported, never hiding the rest."""
    conn = None
    try:
        conn = get_db_connection()
        rows = conn.execute('''
            SELECT id, name, exam_date, created_at, updated_at
            FROM courses
            ORDER BY exam_date
        ''').fetchall()
    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في قراءة المقررات من قاعدة البيانات: {str(e)}")
        return [], True, []
    finally:
        if conn is not None:
            conn.close()

    courses, corrupt = parse_course_rows(rows)
    return courses, False, corrupt


def save_course(course):
    """حفظ أو تحديث مقرر في قاعدة البيانات"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        exam_date_str = course['exam_date'].strftime('%Y-%m-%d') if isinstance(course['exam_date'], date) else course['exam_date']

        cursor.execute('''
            INSERT INTO courses (id, name, exam_date, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                exam_date = excluded.exam_date,
                updated_at = excluded.updated_at
        ''', (
            course['id'],
            course['name'],
            exam_date_str,
            course['created_at'],
            course['updated_at']
        ))

        conn.commit()
        conn.close()
        return True

    except sqlite3.IntegrityError as e:
        if 'UNIQUE constraint failed: courses.name' in str(e):
            st.error(f"⚠️ المقرر '{course['name']}' موجود بالفعل!")
        else:
            st.error(f"⚠️ خطأ في حفظ المقرر: {str(e)}")
        return False
    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في حفظ المقرر: {str(e)}")
        return False
    finally:
        if conn is not None:
            conn.close()


def delete_course(course_id):
    """حذف مقرر من قاعدة البيانات"""
    if not is_uuid(course_id):
        st.error("معرف المقرر غير صالح.")
        return False
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM courses WHERE id = ?', (course_id,))

        conn.commit()
        conn.close()
        course_dir = get_course_files_dir(course_id)
        if is_safe_path(COURSE_FILES_DIR, course_dir) and not os.path.islink(course_dir):
            try:
                os.rmdir(course_dir)  # Remove only an empty directory; never recurse into user files.
            except FileNotFoundError:
                pass
            except OSError:
                queue_notice("warning", "تم حذف المقرر، لكن تعذّر حذف مجلده؛ قد يحتوي ملفات متبقية. لم تُحذف هذه الملفات.")
        return True

    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في حذف المقرر: {str(e)}")
        return False
    finally:
        if conn is not None:
            conn.close()


# ---------- دوال إدارة ملفات PDF ----------
def get_course_files_dir(course_id):
    """الحصول على مجلد ملفات المقرر"""
    course_dir = os.path.join(COURSE_FILES_DIR, course_id)
    return course_dir


def calculate_file_hash(file_content):
    """حساب SHA256 لمحتوى الملف"""
    return hashlib.sha256(file_content).hexdigest()


def load_course_files_metadata(course_id):
    """تحميل metadata الملفات للمقرر من قاعدة البيانات

    Returns:
        tuple: (files_list, is_corrupted)
    """
    conn = None
    try:
        conn = get_db_connection()
        rows = conn.execute('''
            SELECT file_id, original_name, stored_name, text_file, file_hash,
                   file_size, upload_date, status, total_pages, empty_pages, message
            FROM course_files
            WHERE course_id = ?
            ORDER BY upload_date
        ''', (course_id,)).fetchall()
    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في قراءة ملفات المقرر: {str(e)}")
        return None, True
    finally:
        if conn is not None:
            conn.close()

    files = []
    for row in rows:
        empty_pages = []
        if row['empty_pages']:
            try:
                parsed = json.loads(row['empty_pages'])
            except (ValueError, TypeError):
                parsed = []
            if isinstance(parsed, list):
                empty_pages = [p for p in parsed if type(p) is int and p > 0]
        files.append({
            'file_id': row['file_id'],
            'original_name': row['original_name'],
            'stored_name': row['stored_name'],
            'text_file': row['text_file'],
            'file_hash': row['file_hash'],
            'file_size': row['file_size'],
            'upload_date': row['upload_date'],
            'status': row['status'],
            'total_pages': row['total_pages'],
            'empty_pages': empty_pages,
            'message': row['message'] or '',
        })
    return files, False


def save_course_file_metadata(course_id, file_record):
    """حفظ metadata ملف PDF في قاعدة البيانات"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        empty_pages_json = json.dumps(file_record.get('empty_pages', []))

        cursor.execute('''
            INSERT INTO course_files (
                file_id, course_id, original_name, stored_name, text_file,
                file_hash, file_size, upload_date, status, total_pages,
                empty_pages, message
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            file_record['file_id'],
            course_id,
            file_record['original_name'],
            file_record['stored_name'],
            file_record['text_file'],
            file_record['file_hash'],
            file_record['file_size'],
            file_record['upload_date'],
            file_record['status'],
            file_record['total_pages'],
            empty_pages_json,
            file_record.get('message', '')
        ))

        conn.commit()
        conn.close()
        return True

    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في حفظ بيانات الملف: {str(e)}")
        return False
    finally:
        if conn is not None:
            conn.close()


def delete_course_file_metadata(course_id, file_id):
    """حذف سجل ملف PDF من قاعدة البيانات"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('DELETE FROM course_files WHERE course_id = ? AND file_id = ?',
                      (course_id, file_id))

        conn.commit()
        conn.close()
        return True

    except sqlite3.Error as e:
        st.error(f"⚠️ خطأ في حذف بيانات الملف: {str(e)}")
        return False
    finally:
        if conn is not None:
            conn.close()


def extract_text_from_pdf(pdf_path):
    """استخراج النص من ملف PDF"""
    try:
        # محاولة فتح الملف أولاً للتحقق من التشفير
        try:
            reader = PdfReader(pdf_path)
            # محاولة الوصول للصفحات للتحقق من التشفير
            if reader.is_encrypted and not reader.decrypt(""):
                return {
                    'status': 'Encrypted',
                    'total_pages': 0,
                    'text': '',
                    'empty_pages': [],
                    'message': 'الملف محمي بكلمة مرور.'
                }
        except FileNotDecryptedError:
            # ملف مشفر ولم يتم فك تشفيره
            return {
                'status': 'Encrypted',
                'total_pages': 0,
                'text': '',
                'empty_pages': [],
                'message': 'الملف محمي بكلمة مرور.'
            }
        except (PdfReadError, PdfStreamError) as pdf_error:
            # أخطاء قراءة/بنية PDF غير صالحة
            return {
                'status': 'Corrupted',
                'total_pages': 0,
                'text': '',
                'empty_pages': [],
                'message': f'الملف تالف أو بنية PDF غير صالحة: {str(pdf_error)}'
            }
        except Exception as pdf_error:
            # أخطاء أخرى غير متوقعة
            return {
                'status': 'Processing Failed',
                'total_pages': 0,
                'text': '',
                'empty_pages': [],
                'message': f'خطأ غير متوقع في فتح الملف: {str(pdf_error)}'
            }

        # استخراج النص
        total_pages = len(reader.pages)
        extracted_text = []
        empty_pages = []

        for page_num in range(total_pages):
            try:
                page = reader.pages[page_num]
                text = page.extract_text()
                if text and text.strip():
                    extracted_text.append(f"=== صفحة {page_num + 1} ===\n{text}\n")
                else:
                    empty_pages.append(page_num + 1)
            except Exception:
                empty_pages.append(page_num + 1)

        full_text = "\n".join(extracted_text)

        if not full_text.strip():
            return {
                'status': 'No Extractable Text',
                'total_pages': total_pages,
                'text': '',
                'empty_pages': list(range(1, total_pages + 1)),
                'message': 'الملف قد يكون ممسوحًا ضوئيًا. OCR غير متاح حاليًا.'
            }

        return {
            'status': 'Processed Successfully',
            'total_pages': total_pages,
            'text': full_text,
            'empty_pages': empty_pages
        }

    except Exception as e:
        # أخطاء خارجية (ملف غير موجود، صلاحيات، إلخ)
        return {
            'status': 'Processing Failed',
            'total_pages': 0,
            'text': '',
            'empty_pages': [],
            'message': f'فشل معالجة الملف: {str(e)}'
        }


def process_uploaded_pdf(uploaded_file, course_id):
    """معالجة ملف PDF مرفوع"""
    if not is_uuid(course_id):
        return {
            'success': False,
            'message': "⚠️ معرف المقرر غير صالح.",
        }

    # التحقق من حالة files.json أولاً
    existing_files, is_corrupted = load_course_files_metadata(course_id)
    if is_corrupted:
        return {
            'success': False,
            'message': f"⚠️ لا يمكن رفع ملفات. خطأ في قراءة بيانات الملفات.",
            'corrupted_metadata': True
        }

    created_paths = []
    try:
        file_content = uploaded_file.read()
        file_hash = calculate_file_hash(file_content)

        # فحص التكرار
        for existing_file in existing_files:
            if existing_file.get('file_hash') == file_hash:
                return {
                    'success': False,
                    'message': f"⚠️ الملف '{uploaded_file.name}' مرفوع مسبقًا.",
                    'duplicate': True
                }

        # إنشاء اسم تخزين فريد وآمن
        file_id = str(uuid.uuid4())
        safe_filename = f"{file_id}.pdf"
        text_filename = f"{file_id}_text.txt"
        course_dir = get_course_files_dir(course_id)
        pdf_path = os.path.join(course_dir, safe_filename)
        text_path = os.path.join(course_dir, text_filename)
        if not is_safe_path(COURSE_FILES_DIR, course_dir):
            return {
                'success': False,
                'message': "⚠️ مسار مجلد المقرر غير آمن.",
            }
        if not is_safe_path(course_dir, pdf_path) or not is_safe_path(course_dir, text_path):
            return {
                'success': False,
                'message': "⚠️ مسار الملف غير آمن.",
            }
        os.makedirs(course_dir, exist_ok=True)

        # حفظ الملف
        with open(pdf_path, 'xb') as f:
            created_paths.append(pdf_path)
            f.write(file_content)

        # استخراج النص
        extraction_result = extract_text_from_pdf(pdf_path)

        # حفظ النص المستخرج
        with open(text_path, 'x', encoding='utf-8') as f:
            created_paths.append(text_path)
            f.write(extraction_result.get('text', ''))

        # إنشاء سجل الملف
        file_record = {
            'file_id': file_id,
            'original_name': uploaded_file.name,
            'stored_name': safe_filename,
            'text_file': text_filename,
            'file_hash': file_hash,
            'file_size': len(file_content),
            'upload_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'status': extraction_result['status'],
            'total_pages': extraction_result.get('total_pages', 0),
            'empty_pages': extraction_result.get('empty_pages', []),
            'message': extraction_result.get('message', '')
        }

        # حفظ metadata
        if save_course_file_metadata(course_id, file_record):
            return {
                'success': True,
                'message': f"✅ تم رفع '{uploaded_file.name}' بنجاح.",
                'file_record': file_record
            }
        else:
            # فشل حفظ metadata، نحذف الملفات
            cleanup_errors = []
            for path in created_paths:
                try:
                    os.remove(path)
                except OSError:
                    cleanup_errors.append(os.path.basename(path))
            return {
                'success': False,
                'message': f"⚠️ فشل حفظ بيانات الملف '{uploaded_file.name}'." + (" بقايا ملفات: " + ", ".join(cleanup_errors) if cleanup_errors else "")
            }

    except Exception as e:
        cleanup_errors = []
        for path in created_paths:
            try:
                os.remove(path)
            except OSError:
                cleanup_errors.append(os.path.basename(path))
        return {
            'success': False,
            'message': f"⚠️ خطأ في معالجة الملف: {str(e)}" + (" بقايا ملفات: " + ", ".join(cleanup_errors) if cleanup_errors else "")
        }


def delete_course_file(course_id, file_id):
    """حذف ملف PDF بشكل آمن وقابل للاسترجاع"""
    if not is_uuid(course_id):
        return False, "⚠️ معرف المقرر غير صالح"
    if not is_uuid(file_id):
        return False, "⚠️ معرف الملف غير صالح"

    temp_pdf_path = None
    temp_text_path = None
    temp_suffix = None

    try:
        course_dir = get_course_files_dir(course_id)

        # التأكد من أن مجلد المقرر آمن
        if not is_safe_path(COURSE_FILES_DIR, course_dir):
            return False, "⚠️ مسار غير آمن"

        # تحميل metadata
        files_metadata, is_corrupted = load_course_files_metadata(course_id)
        if is_corrupted:
            return False, "⚠️ لا يمكن حذف الملف. خطأ في قراءة البيانات."

        file_record = None
        for f in files_metadata:
            if f['file_id'] == file_id:
                file_record = f
                break

        if not file_record:
            return False, "⚠️ الملف غير موجود"

        # بناء المسارات والتحقق من سلامتها
        pdf_path = os.path.join(course_dir, file_record['stored_name'])
        text_path = os.path.join(course_dir, file_record['text_file'])

        # التحقق من أن كل مسار آمن
        if not is_safe_path(course_dir, pdf_path):
            return False, "⚠️ مسار PDF غير آمن"
        if not is_safe_path(course_dir, text_path):
            return False, "⚠️ مسار ملف النص غير آمن"

        # الخطوة 1: نقل الملفات إلى مسارات مؤقتة (بدلاً من الحذف المباشر)
        temp_suffix = f".deleting_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        temp_pdf_path = pdf_path + temp_suffix
        temp_text_path = text_path + temp_suffix

        # نقل PDF إلى مسار مؤقت
        if os.path.exists(pdf_path):
            try:
                shutil.move(pdf_path, temp_pdf_path)
            except Exception as e:
                return False, f"⚠️ فشل نقل PDF: {str(e)}"

        # نقل ملف النص إلى مسار مؤقت
        if os.path.exists(text_path):
            try:
                shutil.move(text_path, temp_text_path)
            except Exception as e:
                # استرجاع PDF إذا فشل نقل ملف النص
                restore_success = True
                if os.path.exists(temp_pdf_path):
                    try:
                        shutil.move(temp_pdf_path, pdf_path)
                    except Exception:
                        restore_success = False

                if restore_success:
                    return False, f"⚠️ فشل نقل ملف النص: {str(e)}"
                else:
                    return False, f"⚠️ فشل نقل ملف النص وفشل استرجاع PDF. ملف مؤقت: {temp_pdf_path}"

        # الخطوة 2: تحديث قاعدة البيانات
        if not delete_course_file_metadata(course_id, file_id):
            # فشل حذف السجل - استرجاع الملفات
            restore_errors = []

            if os.path.exists(temp_pdf_path):
                try:
                    shutil.move(temp_pdf_path, pdf_path)
                except Exception as e:
                    restore_errors.append(f"PDF: {temp_pdf_path}")

            if os.path.exists(temp_text_path):
                try:
                    shutil.move(temp_text_path, text_path)
                except Exception as e:
                    restore_errors.append(f"Text: {temp_text_path}")

            if restore_errors:
                return False, f"⚠️ فشل تحديث قاعدة البيانات وفشل استرجاع الملفات. ملفات مؤقتة متبقية: {', '.join(restore_errors)}"
            else:
                return False, "⚠️ فشل تحديث قاعدة البيانات. تم استرجاع الملفات بنجاح."

        # الخطوة 3: حذف الملفات المؤقتة نهائياً
        deletion_errors = []
        for temp_path in [temp_pdf_path, temp_text_path]:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception as e:
                    deletion_errors.append(temp_path)

        # إذا فشل الحذف النهائي، الملفات المؤقتة ستبقى لكن العملية نجحت
        # لأن قاعدة البيانات محدّثة والملفات الأصلية غير موجودة
        if deletion_errors:
            # نجاح جزئي - قاعدة البيانات محدّثة لكن الملفات المؤقتة لم تُحذف
            return True, f"✅ تم حذف '{file_record['original_name']}' (تحذير: بقايا ملفات مؤقتة: {', '.join(deletion_errors)})"

        return True, f"✅ تم حذف '{file_record['original_name']}'"

    except Exception as e:
        # استرجاع الملفات في حالة أي خطأ غير متوقع
        restore_errors = []

        if temp_pdf_path and os.path.exists(temp_pdf_path) and temp_suffix:
            pdf_path = temp_pdf_path.replace(temp_suffix, '')
            try:
                shutil.move(temp_pdf_path, pdf_path)
            except Exception:
                restore_errors.append(temp_pdf_path)

        if temp_text_path and os.path.exists(temp_text_path) and temp_suffix:
            text_path = temp_text_path.replace(temp_suffix, '')
            try:
                shutil.move(temp_text_path, text_path)
            except Exception:
                restore_errors.append(temp_text_path)

        if restore_errors:
            return False, f"⚠️ خطأ في حذف الملف: {str(e)}. فشل استرجاع الملفات المؤقتة: {', '.join(restore_errors)}"
        else:
            return False, f"⚠️ خطأ في حذف الملف: {str(e)}"


def reconcile_course_files():
    """Mark rows whose extracted text vanished from disk; returns how many were repaired.

    The extracted text is the only artifact every feature reads, so a row that lost it must
    not keep claiming «Processed Successfully».
    """
    conn = None
    missing = []
    try:
        conn = get_db_connection()
        rows = conn.execute("SELECT file_id, course_id, text_file, status FROM course_files").fetchall()
        missing = missing_lecture_files(rows, COURSE_FILES_DIR)
        if missing:
            conn.executemany(
                "UPDATE course_files SET status = ?, message = ? WHERE file_id = ?",
                [(STATUS_MISSING, MISSING_FILE_MESSAGE, file_id) for file_id in missing],
            )
            conn.commit()
    except sqlite3.Error as e:
        gemini_analysis.logger.warning("Course file reconciliation failed: %s", type(e).__name__)
        return 0
    finally:
        if conn is not None:
            conn.close()
    return len(missing)


# ---------- تهيئة حالة التطبيق ----------
# تهيئة قاعدة البيانات
@st.cache_resource
def initialize_storage(db_path):
    initialize_database()
    gemini_analysis.ensure_analysis_table(get_db_connection)
    quiz_generation.ensure_quiz_table(get_db_connection)
    review_tools.ensure_review_tables(get_db_connection)
    # Cached per process, so the notice is queued outside for every session that opens.
    return reconcile_course_files()


missing_lectures = initialize_storage(DB_PATH)
if missing_lectures:
    queue_notice(
        "warning",
        f"ℹ️ {missing_lectures} محاضرة فقدت ملف نصها، فحُدّثت حالتها إلى «الملف مفقود». احذف سجلها وأعد رفعها.",
    )

st.session_state.courses, database_failed, st.session_state.corrupt_courses = load_courses()
st.session_state.file_corrupted = database_failed

if "courses_loaded" not in st.session_state:
    st.session_state.courses_loaded = True

PAGES = [
    "🏠 الرئيسية",
    "📖 المقررات",
    "📝 الاختبار التشخيصي",
    "🧰 أدوات المراجعة",
    "🗓️ خطة المذاكرة",
    "📈 متابعة الأداء",
    "💬 الشات",
]


def show_home():
    render_notices()
    with st.container(key="notebook_workspace"):
        sources_col, welcome_col, studio_col = st.columns(
            [1.08, 1.95, 1.08], gap="small"
        )

        with sources_col:
            st.markdown("### المصادر")
            add_col, chat_col = st.columns(2, gap="small")
            with add_col:
                st.button(
                    "＋ إضافة مقرر",
                    key="home_add_course",
                    use_container_width=True,
                    on_click=navigate_to,
                    args=(PAGES[1],),
                )
            with chat_col:
                st.button(
                    "＋ فتح الشات",
                    key="home_open_chat",
                    use_container_width=True,
                    on_click=navigate_to,
                    args=(PAGES[6],),
                )

            source_search = st.text_input(
                "ابحث في المقررات",
                placeholder="ابحث في ملفاتك أو أضف محاضرة",
                key="home_source_search",
                label_visibility="collapsed",
            ).strip().casefold()
            courses = st.session_state.get("courses") or []
            has_ready_source = False
            shown_courses = 0
            for course in courses:
                course_name = str(course.get("name", ""))
                files, bad = load_course_files_metadata(course["id"])
                if not bad and files is not None:
                    has_ready_source = has_ready_source or any(
                        item.get("status") == STATUS_PROCESSED for item in files
                    )
                if source_search and source_search not in course_name.casefold():
                    continue
                if bad or files is None:
                    count = "تعذرت القراءة"
                    files = []
                else:
                    count = f"{len(files)} ملف"
                shown_courses += 1
                st.markdown(
                    '<div class="nb-source">'
                    f'<bdi>{html.escape(course_name)}</bdi>'
                    f'<span>{html.escape(count)}</span>'
                    "</div>",
                    unsafe_allow_html=True,
                )

            if not courses:
                st.markdown(
                    '<div class="source-empty">'
                    '<div class="source-empty-icon">▤</div>'
                    "<b>هتلاقي محاضراتك هنا</b><br>"
                    "أضف مقررًا وارفع ملفات محاضراتك، وبعدها اسأل عنها أو جهّز أدوات المراجعة."
                    "</div>",
                    unsafe_allow_html=True,
                )
            elif shown_courses == 0:
                st.info("مفيش مقرر بالاسم ده. جرّب كلمة تانية.")
            elif shown_courses and not has_ready_source:
                st.caption("ارفع ملف محاضرة من صفحة المقررات عشان تبدأ الشات والمراجعة.")

        with welcome_col:
            st.markdown(
                '<div class="welcome-mark">👋</div>'
                '<h1 class="welcome-title">أهلًا، نبدأ دفتر مذاكرتك؟</h1>'
                '<p class="welcome-copy">مساحة جديدة لفهم محاضراتك وتنظيم مذاكرتك. '
                "أضف ملفاتك وسأساعدك على تلخيصها، والإجابة عن أسئلتك، والاستعداد للاختبار."
                "</p>"
                '<p class="welcome-question">تحب تبدأ بإيه؟</p>',
                unsafe_allow_html=True,
            )
            start_cols = st.columns(3, gap="small")
            suggestions = (
                (start_cols[0], "ابدأ بمحاضرة جديدة", PAGES[1], "home_start_lecture"),
                (start_cols[1], "اسأل عن محاضرة", PAGES[6], "home_start_chat"),
                (start_cols[2], "ابدأ المراجعة", PAGES[3], "home_start_review"),
            )
            for column, label, page, key in suggestions:
                with column:
                    st.button(
                        f"{label}  ↗",
                        key=key,
                        use_container_width=True,
                        on_click=navigate_to,
                        args=(page,),
                    )

            st.session_state["home_has_ready_source"] = has_ready_source
            with st.container(key="home_prompt_composer"):
                with st.form("home_prompt_form", clear_on_submit=True, border=False):
                    prompt_col, submit_col = st.columns([6, 0.7], gap="small")
                    with prompt_col:
                        st.text_input(
                            "سؤالك",
                            placeholder="اسأل عن محاضرة أو اكتب «امتحني»",
                            key="home_prompt",
                            label_visibility="collapsed",
                        )
                    with submit_col:
                        st.form_submit_button(
                            "↑",
                            use_container_width=True,
                            on_click=submit_home_prompt,
                        )
            st.caption("إجابات StudyBuddy تعتمد على نص المحاضرات؛ راجع المصدر دائمًا.")

        with studio_col:
            st.markdown("### استوديو المذاكرة")
            st.markdown(
                '<div class="studio-tip">✦ مراجعة أذكى<br>'
                "جهّز بطاقاتك، ثم راجع العناصر التي تحتاج تثبيتًا."
                "</div>",
                unsafe_allow_html=True,
            )
            first_tools = st.columns(2, gap="small")
            tools = (
                (first_tools[0], "ملخص المحاضرة", PAGES[1], "home_summary"),
                (first_tools[1], "بطاقات المراجعة", PAGES[3], "home_flashcards"),
                (first_tools[0], "اختبار تدريبي", PAGES[2], "home_practice_quiz"),
                (first_tools[1], "اسأل عن محاضرتك", PAGES[6], "home_ask"),
                (first_tools[0], "متابعة الأداء", PAGES[5], "home_performance"),
                (first_tools[1], "خطة المذاكرة", PAGES[4], "home_study_plan"),
            )
            for column, label, page, key in tools:
                with column:
                    st.button(
                        label,
                        key=key,
                        use_container_width=True,
                        on_click=navigate_to,
                        args=(page,),
                    )
            st.markdown(
                '<div class="studio-empty">✧<br>'
                "<b>نواتج المذاكرة هتظهر هنا</b><br>"
                "أضف محاضرة، ثم أنشئ ملخصًا أو بطاقات واختبر فهمك."
                "</div>",
                unsafe_allow_html=True,
            )


def show_courses():
    st.header("📖 المقررات")
    render_notices()

    if st.session_state.get('file_corrupted', False):
        st.error("⚠️ لا يمكن إضافة أو حذف مقررات بسبب وجود خطأ في قاعدة البيانات.")
        return

    corrupt_courses = st.session_state.get('corrupt_courses') or []
    if corrupt_courses:
        with st.expander(f"⚠️ {len(corrupt_courses)} مقرر ببيانات تالفة"):
            st.caption("الصفوف دي مخفية من القائمة لأن تاريخ امتحانها غير مقروء. حذف السجل يحذف نتائجه من قاعدة البيانات، وملفاته على القرص تبقى مكانها.")
            for row in corrupt_courses:
                confirmed = st.checkbox("تأكيد حذف السجل التالف", key=f"confirm_corrupt_{row['id']}")
                if st.button(f"🗑️ حذف «{row['name']}»", key=f"delete_corrupt_{row['id']}", disabled=not confirmed):
                    if delete_course(row['id']):
                        st.session_state.corrupt_courses = [c for c in corrupt_courses if c['id'] != row['id']]
                        st.session_state.courses = [c for c in st.session_state.courses if c['id'] != row['id']]
                        queue_notice("success", f"✅ تم حذف السجل التالف: {row['name']}")
                        st.rerun()

    st.write("أضف المادة وموعد امتحانها.")

    with st.form("add_course_form", clear_on_submit=True):
        name = st.text_input("اسم المادة")
        exam_date = st.date_input("موعد الامتحان", min_value=date.today())
        submitted = st.form_submit_button("إضافة المادة")

    if submitted:
        if not name.strip():
            st.error("من فضلك اكتب اسم المادة.")
        else:
            # التحقق من التكرار
            existing_names = [c['name'].lower() for c in st.session_state.courses]
            if name.strip().lower() in existing_names:
                st.error(f"⚠️ المقرر '{name.strip()}' موجود بالفعل!")
            else:
                new_course = {
                    'id': str(uuid.uuid4()),
                    'name': name.strip(),
                    'exam_date': exam_date,
                    'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                }

                if save_course(new_course):
                    st.session_state.courses.append(new_course)
                    queue_notice("success", f"✅ تمت إضافة: {name.strip()}")
                    st.rerun()

    st.divider()

    if st.session_state.courses:
        sorted_courses = sorted(
            st.session_state.courses,
            key=lambda x: x['exam_date']
        )

        st.subheader(f"المقررات المسجلة ({len(sorted_courses)})")

        for idx, c in enumerate(sorted_courses, 1):
            days_left = (c["exam_date"] - date.today()).days
            is_editing = st.session_state.get(f"editing_{c['id']}", False)

            if is_editing:
                with st.form(key=f"edit_form_{c['id']}"):
                    st.write(f"**تعديل المقرر {idx}:**")
                    new_name = st.text_input("اسم المادة", value=c['name'], key=f"name_{c['id']}")
                    new_exam_date = st.date_input(
                        "موعد الامتحان",
                        value=c['exam_date'],
                        min_value=exam_date_minimum(c['exam_date'], date.today()),
                        key=f"date_{c['id']}"
                    )

                    col1, col2 = st.columns(2)
                    with col1:
                        save_btn = st.form_submit_button("💾 حفظ")
                    with col2:
                        cancel_btn = st.form_submit_button("❌ إلغاء")

                    if save_btn:
                        if not new_name.strip():
                            st.error("من فضلك اكتب اسم المادة.")
                        else:
                            name_conflict = False
                            for other_course in st.session_state.courses:
                                if (other_course['id'] != c['id'] and
                                    other_course['name'].lower() == new_name.strip().lower()):
                                    name_conflict = True
                                    break

                            if name_conflict:
                                st.error(f"⚠️ المقرر '{new_name.strip()}' موجود بالفعل!")
                            else:
                                updated_course = {
                                    'id': c['id'],
                                    'name': new_name.strip(),
                                    'exam_date': new_exam_date,
                                    'created_at': c['created_at'],
                                    'updated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                                }

                                if save_course(updated_course):
                                    # تحديث الحالة المحلية
                                    for i, course in enumerate(st.session_state.courses):
                                        if course['id'] == c['id']:
                                            st.session_state.courses[i] = updated_course
                                            break

                                    st.session_state[f"editing_{c['id']}"] = False
                                    queue_notice("success", f"✅ تم تحديث: {new_name.strip()}")
                                    st.rerun()

                    if cancel_btn:
                        st.session_state[f"editing_{c['id']}"] = False
                        st.rerun()
            else:
                col1, col2 = st.columns([5, 1])

                with col1:
                    course_files, metadata_corrupted = load_course_files_metadata(c['id'])
                    files_count = -1 if metadata_corrupted else len(course_files)

                    if metadata_corrupted:
                        file_display = "⚠️ خطأ في القراءة"
                    elif files_count == -1:
                        file_display = "⚠️ خطأ"
                    else:
                        file_display = f"📄 {files_count} ملف"

                    if days_left < 0:
                        st.write(f"{idx}. **{c['name']}** — ⏰ الامتحان انتهى منذ {abs(days_left)} يوم | {file_display}")
                    elif days_left == 0:
                        st.write(f"{idx}. **{c['name']}** — 🔥 الامتحان اليوم! | {file_display}")
                    elif days_left <= 7:
                        st.write(f"{idx}. **{c['name']}** — ⚡ الامتحان بعد {days_left} يوم | {file_display}")
                    else:
                        st.write(f"{idx}. **{c['name']}** — الامتحان بعد {days_left} يوم | {file_display}")

                with col2:
                    with st.popover("⋮", help="More details"):
                        if st.button("✏️ تعديل", key=f"edit_btn_{c['id']}", width="stretch"):
                            st.session_state[f"editing_{c['id']}"] = True
                            st.rerun()

                        confirm_course_delete = st.checkbox("تأكيد حذف المقرر ونتائج اختباراته", key=f"confirm_course_{c['id']}")
                        if st.button("🗑️ حذف", key=f"delete_btn_{c['id']}", width="stretch", disabled=not confirm_course_delete):
                            if metadata_corrupted:
                                st.error(f"⚠️ لا يمكن حذف المقرر. خطأ في قراءة معلومات الملفات.")
                            elif files_count == -1:
                                st.error(f"⚠️ لا يمكن حذف المقرر. لا يمكن قراءة معلومات الملفات.")
                            elif files_count > 0:
                                st.error(f"⚠️ لا يمكن حذف المقرر. يحتوي على {files_count} ملف. احذف الملفات أولاً.")
                            else:
                                if delete_course(c['id']):
                                    # تحديث الحالة المحلية
                                    st.session_state.courses = [
                                        course for course in st.session_state.courses
                                        if course['id'] != c['id']
                                    ]
                                    queue_notice("success", f"✅ تم حذف: {c['name']}")
                                    st.rerun()

                # قسم رفع وعرض ملفات PDF
                with st.expander(f"📄 ملفات PDF للمقرر: {c['name']}", expanded=False):
                    # التحقق من حالة metadata
                    if metadata_corrupted:
                        st.error("⚠️ خطأ في قراءة بيانات ملفات المقرر.")
                    else:
                        upload_version_key = f"upload_version_{c['id']}"
                        upload_version = st.session_state.get(upload_version_key, 0)
                        uploaded_files = st.file_uploader(
                            "رفع ملفات PDF",
                            type=['pdf'],
                            accept_multiple_files=True,
                            key=f"upload_{c['id']}_{upload_version}"
                        )

                        if uploaded_files:
                            if st.button("رفع الملفات", key=f"upload_btn_{c['id']}"):
                                for uploaded_file in uploaded_files:
                                    result = process_uploaded_pdf(uploaded_file, c['id'])
                                    kind = "success" if result["success"] else "warning" if result.get("duplicate") else "error"
                                    queue_notice(kind, result["message"])
                                st.session_state[upload_version_key] = upload_version + 1
                                st.rerun()

                        st.divider()

                        # عرض الملفات المرفوعة
                        if course_files:
                            st.write(f"**الملفات المرفوعة ({len(course_files)}):**")

                            for file_record in course_files:
                                with st.container():
                                    col_a, col_b = st.columns([4, 1])

                                    with col_a:
                                        status_icon = {
                                            'Processed Successfully': '✅',
                                            'No Extractable Text': '⚠️',
                                            'Encrypted': '🔒',
                                            'Corrupted': '💔',
                                            'Processing Failed': '❌',
                                            STATUS_MISSING: '🗂️',
                                        }.get(file_record['status'], '📄')

                                        shown_name = html.escape(file_record['original_name'])
                                        st.markdown(
                                            f"{status_icon} <bdi>{shown_name}</bdi>",
                                            unsafe_allow_html=True,
                                        )
                                        status_ar = {
                                            'Processed Successfully': 'اتعالجت',
                                            'No Extractable Text': 'محتاجة OCR',
                                            'Encrypted': 'مشفرة',
                                            'Corrupted': 'تالفة',
                                            'Processing Failed': 'فشل المعالجة',
                                            STATUS_MISSING: 'الملف مفقود',
                                        }.get(file_record['status'], file_record['status'])
                                        st.caption(
                                            f"الصفحات: {file_record['total_pages']} | الحالة: {status_ar}"
                                        )

                                        if file_record['empty_pages']:
                                            shown_pages = "، ".join(str(p) for p in file_record['empty_pages'][:20])
                                            more = "…" if len(file_record['empty_pages']) > 20 else ""
                                            st.caption(
                                                f"صفحات بلا نص مستخرج، وخارج الشات والاختبار والبطاقات: {shown_pages}{more}"
                                            )

                                        if file_record.get('message'):
                                            st.caption(f"⚠️ {file_record['message']}")

                                    with col_b:
                                        confirm_delete = st.checkbox("تأكيد حذف PDF ونصه وتحليله وبطاقات مراجعته (نتائج الاختبار تبقى)", key=f"confirm_file_{file_record['file_id']}")
                                        if st.button("حذف الملف", key=f"del_file_{file_record['file_id']}", disabled=not confirm_delete):
                                            success, message = delete_course_file(c['id'], file_record['file_id'])
                                            if success:
                                                queue_notice("success", message)
                                                st.rerun()
                                            else:
                                                st.error(message)
                                        if file_record['status'] == STATUS_PROCESSED:
                                            st.button(
                                                "🧰 جهّز بطاقاته",
                                                key=f"prepare_cards_{file_record['file_id']}",
                                                help="ينقلك لأدوات المراجعة مع اختيار هذا الملف.",
                                                on_click=navigate_to,
                                                args=(PAGES[3], {'review_course': c['id'], f'review_file_{c["id"]}': file_record['file_id']}),
                                            )

                                    # معاينة النص
                                    if file_record['status'] == STATUS_PROCESSED:
                                        course_dir = get_course_files_dir(c['id'])
                                        text_path = os.path.join(course_dir, file_record['text_file'])
                                        if not is_safe_path(course_dir, text_path):
                                            st.warning("⚠️ مسار النص المستخرج غير آمن؛ لم تُعرض المعاينة.")
                                        elif not os.path.exists(text_path):
                                            st.warning("⚠️ ملف النص المستخرج غير موجود؛ أعد رفع المحاضرة.")
                                        else:
                                            with st.expander("👁️ معاينة النص المستخرج"):
                                                try:
                                                    with open(text_path, 'r', encoding='utf-8') as f:
                                                        text_content = f.read()
                                                        preview = text_content[:1000]
                                                        if len(text_content) > 1000:
                                                            preview += "\n\n... (تم عرض أول 1000 حرف)"
                                                        st.text(preview)
                                                except OSError as e:
                                                    st.error(f"خطأ في قراءة النص: {str(e)}")

                                    gemini_analysis.render_file_analysis(c['id'], file_record, get_db_connection, get_course_files_dir, is_safe_path)

                                    st.divider()
                        else:
                            st.info("لا توجد ملفات مرفوعة لهذا المقرر.")

        st.success("✅ المقررات محفوظة في قاعدة بيانات SQLite")
    else:
        st.write("لا توجد مواد مضافة بعد.")


# ---------- التنقل ----------
def remember_provider_key(widget_key, stored_key):
    st.session_state[stored_key] = st.session_state[widget_key]


def render_app_header():
    st.session_state.setdefault("llm_provider", "5abeer")
    provider = st.session_state.get("llm_provider", "5abeer")
    has_api_key = bool(gemini_analysis.get_gemini_api_key())
    api_label = "API جاهز" if has_api_key else "إعداد API"

    with st.container(key="app_topbar"):
        brand_col, api_col, menu_col = st.columns([6, 1.7, 1.1], gap="small")
        with brand_col:
            st.markdown(
                '<div class="app-brand">'
                '<span class="app-brand-mark">⌂</span>'
                '<div><div class="app-brand-title">StudyBuddy</div>'
                '<div class="app-brand-caption">دفتر مذاكرتك</div></div>'
                "</div>",
                unsafe_allow_html=True,
            )

        # Keep provider setup first in the header so it is visible before study actions.
        with api_col:
            with st.popover(f"🔑 {api_label}", use_container_width=True):
                st.markdown("### إعداد الـAPI")
                st.selectbox(
                    "مزود النموذج",
                    ["5abeer", "Google Gemini", "OpenRouter"],
                    key="llm_provider",
                )
                provider = st.session_state.get("llm_provider", "5abeer")
                if provider == "5abeer":
                    st.session_state.setdefault(
                        "_khabeer_session_key",
                        st.session_state.get("khabeer_session_key", ""),
                    )
                    st.text_input(
                        "مفتاح 5abeer API",
                        type="password",
                        key="_khabeer_session_key",
                        on_change=remember_provider_key,
                        args=("_khabeer_session_key", "khabeer_session_key"),
                    )
                    st.caption("متوافق مع OpenAI · النموذج gemini-4-argon")
                elif provider == "OpenRouter":
                    st.session_state.setdefault("openrouter_model", gemini_analysis.OPENROUTER_DEFAULT_MODEL)
                    st.session_state.setdefault(
                        "_openrouter_session_key",
                        st.session_state.get("openrouter_session_key", ""),
                    )
                    st.text_input(
                        "مفتاح OpenRouter API",
                        type="password",
                        key="_openrouter_session_key",
                        on_change=remember_provider_key,
                        args=("_openrouter_session_key", "openrouter_session_key"),
                    )
                    st.text_input(
                        "معرّف النموذج",
                        key="openrouter_model",
                        help="مثال: openai/gpt-4o-mini. استخدم المعرّف الظاهر في OpenRouter.",
                    )
                    st.caption("متوافق مع OpenAI · يمكنك اختيار أي نموذج متاح في حسابك على OpenRouter.")
                else:
                    st.session_state.setdefault(
                        "_gemini_session_key",
                        st.session_state.get("gemini_session_key", ""),
                    )
                    st.text_input(
                        "مفتاح Gemini API",
                        type="password",
                        key="_gemini_session_key",
                        on_change=remember_provider_key,
                        args=("_gemini_session_key", "gemini_session_key"),
                    )
                    st.caption("مفتاح Google AI Studio.")
                st.caption("المفتاح المدخل هنا يظل في جلسة التطبيق فقط.")
                if has_api_key:
                    st.success("المفتاح متاح للمزود المختار.")
                else:
                    st.info("أدخل مفتاح الـAPI قبل إنشاء الملخصات أو الاختبارات.")

        with menu_col:
            with st.popover("☰ القائمة", use_container_width=True):
                st.radio(
                    "التنقل بين صفحات StudyBuddy",
                    PAGES,
                    label_visibility="collapsed",
                    key="nav_page",
                )


render_app_header()
page = st.session_state.get("nav_page", PAGES[0])
if page not in PAGES:
    page = PAGES[0]

if page == PAGES[0]:
    show_home()
elif page == PAGES[1]:
    show_courses()
elif page == PAGES[2]:
    quiz_generation.show_quiz_page(st.session_state.courses, load_course_files_metadata, get_course_files_dir, is_safe_path, get_db_connection, gemini_analysis.load_analysis)
elif page == PAGES[3]:
    review_tools.show_review_page(st.session_state.courses, load_course_files_metadata, get_course_files_dir, is_safe_path, get_db_connection, gemini_analysis.load_analysis)
elif page == PAGES[4]:
    study_plan.show_study_plan_page(
        st.session_state.courses, get_db_connection, review_tools.course_review_summary(get_db_connection))
elif page == PAGES[5]:
    quiz_generation.show_performance_page(
        st.session_state.courses, get_db_connection, review_summary=review_tools.course_review_summary(get_db_connection))
elif page == PAGES[6]:
    open_chat_page()
