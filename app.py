import streamlit as st
from datetime import date, datetime
import json
import os
import uuid
import shutil
import hashlib, gemini_analysis, quiz_generation
import review_tools
import chat_page
from app_logic import exam_date_minimum
import sqlite3
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError, PdfStreamError

# ---------- إعداد الصفحة ----------
st.set_page_config(
    page_title="Study Buddy Agent",
    page_icon="📚",
    layout="wide",
)

# ---------- دعم الاتجاه من اليمين لليسار ----------
st.markdown(
    """
    <style>
    html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] {
        direction: rtl;
        text-align: right;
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
        conn.close()
    finally:
        conn.close()


# ---------- دوال إدارة المقررات ----------
def load_courses():
    """تحميل المقررات من قاعدة البيانات"""
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT id, name, exam_date, created_at, updated_at
            FROM courses
            ORDER BY exam_date
        ''')

        rows = cursor.fetchall()
        conn.close()

        courses = []
        for row in rows:
            course = {
                'id': row['id'],
                'name': row['name'],
                'exam_date': datetime.strptime(row['exam_date'], '%Y-%m-%d').date(),
                'created_at': row['created_at'],
                'updated_at': row['updated_at']
            }
            courses.append(course)

        return courses, False

    except (sqlite3.Error, ValueError) as e:
        st.error(f"⚠️ خطأ في قراءة المقررات من قاعدة البيانات: {str(e)}")
        return [], True
    finally:
        if conn is not None:
            conn.close()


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
    try:
        uuid.UUID(course_id)
    except (ValueError, AttributeError, TypeError):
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
        cursor = conn.cursor()

        cursor.execute('''
            SELECT file_id, original_name, stored_name, text_file, file_hash,
                   file_size, upload_date, status, total_pages, empty_pages, message
            FROM course_files
            WHERE course_id = ?
            ORDER BY upload_date
        ''', (course_id,))

        rows = cursor.fetchall()
        conn.close()

        files = []
        for row in rows:
            file_record = {
                'file_id': row['file_id'],
                'original_name': row['original_name'],
                'stored_name': row['stored_name'],
                'text_file': row['text_file'],
                'file_hash': row['file_hash'],
                'file_size': row['file_size'],
                'upload_date': row['upload_date'],
                'status': row['status'],
                'total_pages': row['total_pages'],
                'empty_pages': json.loads(row['empty_pages']) if row['empty_pages'] else [],
                'message': row['message'] or ''
            }
            files.append(file_record)

        return files, False

    except (sqlite3.Error, ValueError, TypeError) as e:
        st.error(f"⚠️ خطأ في قراءة ملفات المقرر: {str(e)}")
        return None, True
    finally:
        if conn is not None:
            conn.close()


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
        course_dir = get_course_files_dir(course_id)
        os.makedirs(course_dir, exist_ok=True)
        pdf_path = os.path.join(course_dir, safe_filename)

        # حفظ الملف
        with open(pdf_path, 'xb') as f:
            created_paths.append(pdf_path)
            f.write(file_content)

        # استخراج النص
        extraction_result = extract_text_from_pdf(pdf_path)

        # حفظ النص المستخرج
        text_filename = f"{file_id}_text.txt"
        text_path = os.path.join(course_dir, text_filename)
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


def is_safe_path(basedir, path):
    """التحقق من أن المسار آمن ويقع داخل المجلد الأساسي"""
    # تحويل المسارات إلى مسارات مطلقة وحقيقية
    real_basedir = os.path.realpath(basedir)
    real_path = os.path.realpath(path)

    # التحقق من أن المسار يبدأ بالمجلد الأساسي
    # استخدام os.path.commonpath للتأكد من عدم وجود path traversal
    try:
        common = os.path.commonpath([real_basedir, real_path])
        return common == real_basedir
    except ValueError:
        # مسارات على أقراص مختلفة في Windows
        return False


def delete_course_file(course_id, file_id):
    """حذف ملف PDF بشكل آمن وقابل للاسترجاع"""
    # التحقق من صحة course_id (يجب أن يكون UUID صالح)
    try:
        uuid.UUID(course_id)
    except (ValueError, AttributeError):
        return False, "⚠️ معرف المقرر غير صالح"

    # التحقق من صحة file_id
    try:
        uuid.UUID(file_id)
    except (ValueError, AttributeError):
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


def count_course_files(course_id):
    """عد عدد ملفات المقرر"""
    files, is_corrupted = load_course_files_metadata(course_id)
    if is_corrupted:
        return -1  # إشارة لخطأ
    return len(files)


def has_corrupted_metadata(course_id):
    """التحقق من وجود خطأ في قراءة metadata"""
    _, is_corrupted = load_course_files_metadata(course_id)
    return is_corrupted


# ---------- تهيئة حالة التطبيق ----------
# تهيئة قاعدة البيانات
@st.cache_resource
def initialize_storage(db_path):
    initialize_database()
    gemini_analysis.ensure_analysis_table(get_db_connection)
    quiz_generation.ensure_quiz_table(get_db_connection)
    review_tools.ensure_review_tables(get_db_connection)
    return db_path


initialize_storage(DB_PATH)

st.session_state.courses, file_corrupted = load_courses()
st.session_state.file_corrupted = file_corrupted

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
    st.title("📚 Study Buddy Agent")
    st.subheader("مساعدك الذكي الشخصي للاستعداد للامتحانات")
    st.write(
        "التطبيق هيساعدك تقرأ محاضراتك، تعرف نقاط ضعفك، "
        "وتذاكر بخطة بتتعدل حسب مستواك وموعد الامتحان."
    )
    st.info("المتاح حاليًا: المقررات وملفات PDF، تحليل المحتوى، الاختبارات، بطاقات المراجعة والتمارين مع حفظ التقدم.")
    st.markdown(
        """
        **الوظائف الحالية:**
        - ✅ إضافة المقررات ومواعيد الامتحانات
        - ✅ تعديل المقررات (الاسم وموعد الامتحان)
        - ✅ حذف المقررات
        - ✅ حفظ دائم للمقررات (SQLite)
        - ✅ معرفات ثابتة لكل مقرر
        - ✅ رفع ملفات PDF للمقررات
        - ✅ استخراج النص من ملفات PDF
        - ✅ كشف التكرار والملفات المشفرة والتالفة
        - ✅ تحليل المحاضرات واستخراج الموضوعات عبر Google Gemini أو 5abeer
        - ✅ إنشاء اختبار تشخيصي وحفظ النتائج في SQLite
        - ✅ عرض مستوى الأداء والموضوعات التي تحتاج مراجعة
        - ✅ بطاقات استرجاع من المحاضرات وتمارين بتصحيح فوري وحفظ التقدم

        **اللي لسه محتاج تطوير:**
        - خطة مذاكرة تتكيف مع الوقت ونتائج الاختبارات
        - OCR للملفات المصورة بعد الاتفاق عليه
        """
    )


def show_courses():
    st.header("📖 المقررات")
    render_notices()

    if st.session_state.get('file_corrupted', False):
        st.error("⚠️ لا يمكن إضافة أو حذف مقررات بسبب وجود خطأ في قاعدة البيانات.")
        return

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
                                            'Processing Failed': '❌'
                                        }.get(file_record['status'], '📄')

                                        st.write(f"{status_icon} **{file_record['original_name']}**")
                                        st.caption(
                                            f"الصفحات: {file_record['total_pages']} | "
                                            f"الحالة: {file_record['status']}"
                                        )

                                        if file_record.get('message'):
                                            st.caption(f"⚠️ {file_record['message']}")

                                    with col_b:
                                        confirm_delete = st.checkbox("تأكيد حذف PDF ونصه وتحليله وبطاقات مراجعته؛ نتائج الاختبار التشخيصي ستبقى", key=f"confirm_file_{file_record['file_id']}")
                                        if st.button("حذف الملف", key=f"del_file_{file_record['file_id']}", disabled=not confirm_delete):
                                            success, message = delete_course_file(c['id'], file_record['file_id'])
                                            if success:
                                                queue_notice("success", message)
                                                st.rerun()
                                            else:
                                                st.error(message)

                                    # معاينة النص
                                    if file_record['status'] == 'Processed Successfully':
                                        text_path = os.path.join(
                                            get_course_files_dir(c['id']),
                                            file_record['text_file']
                                        )
                                        if os.path.exists(text_path):
                                            with st.expander("👁️ معاينة النص المستخرج"):
                                                try:
                                                    with open(text_path, 'r', encoding='utf-8') as f:
                                                        text_content = f.read()
                                                        preview = text_content[:1000]
                                                        if len(text_content) > 1000:
                                                            preview += "\n\n... (تم عرض أول 1000 حرف)"
                                                        st.text(preview)
                                                except Exception as e:
                                                    st.error(f"خطأ في قراءة النص: {str(e)}")

                                    gemini_analysis.render_file_analysis(c['id'], file_record, get_db_connection, get_course_files_dir, is_safe_path)

                                    st.divider()
                        else:
                            st.info("لا توجد ملفات مرفوعة لهذا المقرر.")

        st.success("✅ المقررات محفوظة في قاعدة بيانات SQLite")
    else:
        st.write("لا توجد مواد مضافة بعد.")


def show_coming_soon(title, phase):
    st.header(title)
    st.info(f"الصفحة دي لسه غير متاحة. هتتنفذ في {phase}.")


# ---------- التنقل ----------
st.sidebar.title("📚 Study Buddy")


def remember_provider_key(widget_key, stored_key):
    st.session_state[stored_key] = st.session_state[widget_key]


with st.sidebar.expander("🔐 إعداد مفتاح Gemini", expanded=False):
    st.session_state.setdefault("llm_provider", "5abeer")
    st.selectbox("مزود النموذج", ["Google Gemini", "5abeer"], key="llm_provider")
    provider = st.session_state.get("llm_provider", "Google Gemini")
    if provider == "5abeer":
        st.caption("5abeer API متوافق مع OpenAI. المفتاح يظل في جلسة التطبيق فقط.")
        st.session_state.setdefault("_khabeer_session_key", st.session_state.get("khabeer_session_key", ""))
        st.text_input("مفتاح 5abeer API", type="password", key="_khabeer_session_key",
                      on_change=remember_provider_key, args=("_khabeer_session_key", "khabeer_session_key"))
        st.caption("النموذج: gemini-4-argon")
    else:
        st.caption("الصق مفتاح Google AI Studio هنا. المفتاح يظل في جلسة التطبيق فقط.")
        st.session_state.setdefault("_gemini_session_key", st.session_state.get("gemini_session_key", ""))
        st.text_input(
            "مفتاح Gemini API",
            type="password",
            key="_gemini_session_key",
            on_change=remember_provider_key,
            args=("_gemini_session_key", "gemini_session_key"),
            help="مفتاح Google AI Studio الخاص بـ Gemini.",
        )
page = st.sidebar.radio("القائمة", PAGES)

if page == PAGES[0]:
    show_home()
elif page == PAGES[1]:
    show_courses()
elif page == PAGES[2]:
    quiz_generation.show_quiz_page(st.session_state.courses, load_course_files_metadata, get_course_files_dir, is_safe_path, get_db_connection, gemini_analysis.load_analysis)
elif page == PAGES[3]:
    review_tools.show_review_page(st.session_state.courses, load_course_files_metadata, get_course_files_dir, is_safe_path, get_db_connection, gemini_analysis.load_analysis)
elif page == PAGES[4]:
    show_coming_soon("🗓️ خطة المذاكرة", "المرحلة 8")
elif page == PAGES[5]:
    quiz_generation.show_performance_page(st.session_state.courses, get_db_connection)
elif page == PAGES[6]:
    chat_page.show_chat_page(st.session_state.courses, load_course_files_metadata, get_course_files_dir, is_safe_path, get_db_connection, gemini_analysis.load_analysis)
