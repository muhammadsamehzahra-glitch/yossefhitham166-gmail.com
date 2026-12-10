"""Persistent lecture flashcards and ungraded multiple-choice practice."""
import hashlib
import json
import sqlite3
import uuid
from datetime import datetime

import streamlit as st

import gemini_analysis as ga
import quiz_generation as qg
from app_logic import isolate_bidi

CARDS = "بطاقات المراجعة"
PRACTICE = "تمارين اختيار من متعدد"


def ensure_review_tables(get_db_connection):
    conn = get_db_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS review_items (
                item_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, file_id TEXT NOT NULL,
                kind TEXT NOT NULL CHECK(kind IN ('note','question')),
                topic TEXT NOT NULL, prompt TEXT NOT NULL, answer TEXT NOT NULL,
                options_json TEXT NOT NULL, correct_index INTEGER, explanation TEXT NOT NULL,
                pages_json TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL,
                FOREIGN KEY(course_id) REFERENCES courses(id) ON DELETE CASCADE,
                FOREIGN KEY(file_id) REFERENCES course_files(file_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_review_items_file ON review_items(file_id);
            CREATE TABLE IF NOT EXISTS review_events (
                event_id TEXT PRIMARY KEY, item_id TEXT NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('cards','practice')),
                outcome INTEGER NOT NULL CHECK(outcome IN (0,1)),
                answer_index INTEGER, reviewed_at TEXT NOT NULL,
                FOREIGN KEY(item_id) REFERENCES review_items(item_id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_review_events_item ON review_events(item_id,mode);
        """)
        conn.commit()
    finally:
        conn.close()


def _item(kind, topic, prompt, answer, source, pages=None, options=None, correct_index=None, explanation=""):
    return {"kind": kind, "topic": topic, "prompt": prompt, "answer": answer,
            "source": source, "pages": pages or [], "options": options or [],
            "correct_index": correct_index, "explanation": explanation}


def question_items(questions, source="سؤال اختبار محفوظ"):
    items = []
    for question in questions:
        # The common validator checks an individual question without weakening the quiz schema.
        q = qg.normalize_quiz({"questions": [question] * qg.NUM_QUESTIONS})[0]
        items.append(_item("question", q["topic"] or "عام", q["question"],
                           q["options"][q["correct_index"]], source, options=q["options"],
                           correct_index=q["correct_index"], explanation=q["explanation"]))
    return items


def make_source_cards(text, analysis=None):
    """Use saved summaries or literal excerpts; never invent answers without a model."""
    if not text or not text.strip():
        return []
    matches = list(ga.PAGE_MARKER_RE.finditer(text))
    pages = {}
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[match.end():end].strip()
        if body:
            pages[int(match.group(1))] = body
    cards = []
    analysis = analysis or {}
    summary = analysis.get("summary")
    if isinstance(summary, str) and summary.strip():
        cards.append(_item("note", "ملخص المحاضرة", "استرجع الأفكار الأساسية للمحاضرة قبل إظهار الملخص.",
                           summary.strip(), "ملخص التحليل المحفوظ"))
    for topic in (analysis.get("topics") or [])[:40]:
        if not isinstance(topic, dict) or not isinstance(topic.get("title"), str):
            continue
        page_numbers = [p for p in topic.get("pages", []) if type(p) is int and p in pages]
        if not page_numbers:
            continue
        excerpts = [f"صفحة {p}:\n{pages[p][:700]}" for p in page_numbers[:3]]
        cards.append(_item("note", topic["title"], "اشرح الفكرة بكلماتك: " + topic["title"],
                           "\n\n".join(excerpts), "مقتطفات من النص الأصلي؛ قد لا تغطي الموضوع كاملًا", page_numbers[:3]))
    if len(cards) <= (1 if summary else 0):
        page_numbers = list(pages)
        count = min(40, len(page_numbers))
        indices = [round(i * (len(page_numbers) - 1) / max(1, count - 1)) for i in range(count)]
        for idx in indices:
            p = page_numbers[idx]
            cards.append(_item("note", "صفحة " + str(p), "استرجع الأفكار الواردة في صفحة " + str(p) + " ثم قارن بالنص.",
                               pages[p][:1800], "مقتطف من النص الأصلي", [p]))
        if not pages:
            cards.append(_item("note", "المحاضرة", "استرجع الأفكار الأساسية ثم قارن بالنص.",
                               text.strip()[:1800], "مقتطف من النص الأصلي"))
    return cards


def save_items(get_db_connection, course_id, file_id, items):
    conn = get_db_connection()
    try:
        if not conn.execute("SELECT 1 FROM course_files WHERE course_id=? AND file_id=?", (course_id, file_id)).fetchone():
            raise ValueError("Lecture no longer exists")
        added = 0
        for item in items:
            payload = json.dumps({key: value for key, value in item.items() if key != "source"}, ensure_ascii=False, sort_keys=True)
            item_id = hashlib.sha256((file_id + payload).encode()).hexdigest()
            cursor = conn.execute("""INSERT INTO review_items
                (item_id,course_id,file_id,kind,topic,prompt,answer,options_json,correct_index,
                 explanation,pages_json,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(item_id) DO NOTHING""", (
                item_id, course_id, file_id, item["kind"], item["topic"], item["prompt"], item["answer"],
                json.dumps(item["options"], ensure_ascii=False), item["correct_index"], item["explanation"],
                json.dumps(item["pages"]), item["source"], datetime.now().isoformat(timespec="seconds")))
            added += cursor.rowcount
        conn.commit()
        return added
    finally:
        conn.close()


def load_items(get_db_connection, file_id, mode):
    conn = get_db_connection()
    try:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""SELECT ri.*,
            (SELECT COUNT(*) FROM review_events e WHERE e.item_id=ri.item_id AND e.mode=?) AS attempts,
            (SELECT COUNT(*) FROM review_events e WHERE e.item_id=ri.item_id AND e.mode=? AND e.outcome=1) AS correct_count,
            (SELECT outcome FROM review_events e WHERE e.item_id=ri.item_id AND e.mode=? ORDER BY e.rowid DESC LIMIT 1) AS last_outcome
            FROM review_items ri WHERE file_id=? AND (?='cards' OR kind='question')
            ORDER BY ri.created_at,ri.rowid""", (mode, mode, mode, file_id, mode)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            try:
                options = json.loads(item.pop("options_json"))
                pages = json.loads(item.pop("pages_json"))
            except (ValueError, TypeError):
                ga.logger.warning("Skipped unreadable review item")
                continue
            if not isinstance(options, list) or not isinstance(pages, list):
                ga.logger.warning("Skipped review item with a non-list payload")
                continue
            item["options"], item["pages"] = options, pages
            items.append(item)
        return items
    finally:
        conn.close()


def course_review_summary(get_db_connection):
    """Per-course card counts and the latest card self-assessment, for performance and planning.

    A read failure returns an empty summary so the performance and study-plan pages still render.
    """
    conn = None
    try:
        conn = get_db_connection()
        rows = conn.execute("""
            SELECT ri.course_id,
                (SELECT e.outcome FROM review_events e WHERE e.item_id=ri.item_id AND e.mode='cards'
                    ORDER BY e.rowid DESC LIMIT 1) AS card_outcome,
                (SELECT e.reviewed_at FROM review_events e WHERE e.item_id=ri.item_id AND e.mode='cards'
                    ORDER BY e.rowid DESC LIMIT 1) AS card_reviewed_at
            FROM review_items ri
        """).fetchall()
    except sqlite3.Error:
        ga.logger.warning("Review summary could not be read")
        return {}
    finally:
        if conn is not None:
            conn.close()
    summary = {}
    for course_id, card_outcome, card_reviewed_at in rows:
        course = summary.setdefault(course_id, {
            "cards_total": 0, "cards_mastered": 0, "cards_needs_review": 0,
            "last_reviewed_at": None, "last_outcome": None,
        })
        course["cards_total"] += 1
        if card_outcome == 1:
            course["cards_mastered"] += 1
        elif card_outcome == 0:
            course["cards_needs_review"] += 1
        if card_reviewed_at and (course["last_reviewed_at"] is None
                                 or card_reviewed_at > course["last_reviewed_at"]):
            course["last_reviewed_at"], course["last_outcome"] = card_reviewed_at, card_outcome
    return summary


def save_event(get_db_connection, event):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT kind,correct_index FROM review_items WHERE item_id=?", (event["item_id"],)).fetchone()
        if not row or event["mode"] not in ("cards", "practice"):
            raise ValueError("Invalid review item or mode")
        answer = event.get("answer_index")
        if type(event["outcome"]) is not bool:
            raise ValueError("Invalid outcome")
        if event["mode"] == "practice":
            if row[0] != "question" or type(answer) is not int or not 0 <= answer < 4:
                raise ValueError("Invalid practice answer")
            if event["outcome"] != (answer == row[1]):
                raise ValueError("Incorrect answer grading")
        elif answer is not None:
            raise ValueError("Cards use self-assessment, not answer indices")
        values = (event["item_id"], event["mode"], int(event["outcome"]), answer)
        cursor = conn.execute("""INSERT INTO review_events
            (event_id,item_id,mode,outcome,answer_index,reviewed_at) VALUES (?,?,?,?,?,?)
            ON CONFLICT(event_id) DO NOTHING""", (event["event_id"], *values, datetime.now().isoformat(timespec="seconds")))
        if not cursor.rowcount:
            existing = conn.execute("SELECT item_id,mode,outcome,answer_index FROM review_events WHERE event_id=?", (event["event_id"],)).fetchone()
            if tuple(existing) != values:
                raise ValueError("Conflicting review submission")
        conn.commit()
    finally:
        conn.close()


def import_quiz_items(get_db_connection, file_id):
    conn = get_db_connection()
    try:
        rows = conn.execute("SELECT questions_json FROM quiz_attempts WHERE file_id=?", (file_id,)).fetchall()
    finally:
        conn.close()
    items = []
    for row in rows:
        try:
            items.extend(question_items(json.loads(row[0])))
        except (ValueError, TypeError):
            ga.logger.warning("Skipped invalid saved quiz in review import")
    return items


def _write_pending(get_db_connection):
    pending = st.session_state["review_pending_write"]
    if pending["type"] == "items":
        added = save_items(get_db_connection, pending["course_id"], pending["file_id"], pending["items"])
        st.session_state["review_notice"] = f"تمت إضافة {added} بطاقة أو تمرين جديد. العناصر الموجودة محفوظة بدون تكرار."
        if pending.get("sampled"):
            st.session_state["review_notice"] += " استُخدمت مقتطفات موزعة من المحاضرة ضمن حد 60,000 حرف؛ التمارين لا تغطي كل التفاصيل."
    else:
        save_event(get_db_connection, pending["event"])
        st.session_state["review_feedback"] = pending["event"]
    del st.session_state["review_pending_write"]


def _submit_write(get_db_connection, pending):
    st.session_state["review_pending_write"] = pending
    try:
        _write_pending(get_db_connection)
    except Exception as exc:
        ga.logger.warning("Review save failed: %s", type(exc).__name__)
    st.rerun()


def _move_cursor(context, count, step, pinned_out=False):
    key = "review_cursor_" + context
    position = st.session_state.get(key, 0) % count
    if pinned_out:
        # The answered item leaves the filtered list once its feedback is cleared,
        # so the next item takes over its index and must not be skipped.
        count -= 1
        step = min(step, 0)
    st.session_state[key] = (position + step) % count
    st.session_state.pop("review_feedback", None)


def _clear_feedback():
    st.session_state.pop("review_feedback", None)


def _topic_titles(analysis):
    topics = analysis.get("topics") if isinstance(analysis, dict) else None
    return [t["title"] for t in topics or [] if isinstance(t, dict) and isinstance(t.get("title"), str) and t["title"].strip()]


def show_review_page(courses, load_files, get_course_dir, is_safe_path, get_db_connection, load_analysis):
    st.header("🧰 أدوات المراجعة والتمارين")
    st.caption("بطاقات للاسترجاع وتمارين بتصحيح فوري. تقدم التدريب محفوظ، ودرجاته مستقلة عن الاختبار التشخيصي.")
    if st.session_state.get("review_pending_write"):
        st.error("تعذّر حفظ آخر عملية مراجعة. المحتوى أو إجابتك محفوظان في الجلسة؛ أعد الحفظ قبل المتابعة.")
        pending = st.session_state["review_pending_write"]
        if pending["type"] == "event":
            st.text("تقييمك: " + ("متقن / صحيح" if pending["event"]["outcome"] else "يحتاج مراجعة / غير صحيح"))
        if st.button("إعادة حفظ المراجعة", key="review_retry_write"):
            try:
                _write_pending(get_db_connection)
                st.rerun()
            except Exception:
                st.error("الحفظ ما زال غير متاح. احتفظ بالنتيجة قبل إغلاق الجلسة.")
        if st.button("تجاهل العملية غير المحفوظة", key="review_discard_write"):
            del st.session_state["review_pending_write"]
            st.rerun()
        return
    notice = st.session_state.pop("review_notice", None)
    if notice:
        st.success(notice)
    if not courses:
        st.info("أضف مقررًا وارفع محاضرة PDF من صفحة المقررات أولًا.")
        return
    names = {course["id"]: course["name"] for course in courses}
    course_id = st.selectbox("مقرر المراجعة", list(names), format_func=lambda cid: isolate_bidi(names[cid]),
                             key="review_course")
    files, corrupted = load_files(course_id)
    if corrupted or files is None:
        st.error("تعذّرت قراءة ملفات المقرر.")
        return
    ready = {file["file_id"]: file for file in files if file["status"] == "Processed Successfully"}
    if not ready:
        st.info("لا توجد محاضرة بنص قابل للاستخراج. ارفع PDF نصيًا؛ الملفات المصورة تحتاج OCR غير المتاح حاليًا.")
        return
    file_id = st.selectbox("محاضرة المراجعة", list(ready),
                           format_func=lambda fid: isolate_bidi(ready[fid]["original_name"]),
                           key="review_file_" + course_id)
    if st.session_state.get("review_mode") not in (CARDS, PRACTICE):
        # Clicking the selected option clears a segmented control; keep the last chosen mode instead.
        st.session_state["review_mode"] = st.session_state.get("review_last_mode", CARDS)
    mode_label = st.segmented_control("طريقة المراجعة", [CARDS, PRACTICE], key="review_mode")
    st.session_state["review_last_mode"] = mode_label
    mode = "practice" if mode_label == PRACTICE else "cards"
    with st.expander("إضافة بطاقات وأسئلة للمحاضرة", expanded=True):
        st.caption("تجهيز البطاقات واستيراد الأسئلة المحفوظة يعملان محليًا. التوليد الجديد يرسل نص المحاضرة إلى مزود النموذج المختار.")
        if st.button("تجهيز بطاقات من المحاضرة", key="review_prepare"):
            text, error = ga._read_extracted_text(course_id, ready[file_id], get_course_dir, is_safe_path)
            if error:
                st.error(error)
            else:
                cards = make_source_cards(text, load_analysis(get_db_connection, file_id))
                if not cards:
                    st.warning("النص المستخرج فارغ؛ لا يمكن تجهيز بطاقات منه.")
                else:
                    _submit_write(get_db_connection, {"type": "items", "course_id": course_id, "file_id": file_id, "items": cards})
        if st.button("استيراد أسئلة الاختبارات السابقة", key="review_import"):
            imported = import_quiz_items(get_db_connection, file_id)
            if not imported:
                st.info("لا توجد أسئلة اختبار محفوظة لهذه المحاضرة. يمكنك توليد تمارين جديدة بالزر التالي.")
            else:
                _submit_write(get_db_connection, {"type": "items", "course_id": course_id, "file_id": file_id, "items": imported})
        if st.button("توليد 5 تمارين جديدة", key="review_generate"):
            text, error = ga._read_extracted_text(course_id, ready[file_id], get_course_dir, is_safe_path)
            if error:
                st.error(error)
            else:
                analysis = load_analysis(get_db_connection, file_id)
                with st.spinner("جاري توليد تمارين من المحاضرة..."):
                    questions, error = qg.generate_quiz(text, topic_titles=_topic_titles(analysis))
                if error:
                    st.error(error)
                else:
                    _submit_write(get_db_connection, {"type": "items", "course_id": course_id, "file_id": file_id,
                                                      "items": question_items(questions, "تمرين مولّد من المحاضرة"), "sampled": len(text) > qg.QUIZ_TEXT_CHARS})
    if ready[file_id].get("total_pages", 0) > 40:
        st.caption("البطاقات مقتطفات مختارة وليست تغطية كاملة للمحاضرة. التمارين المولّدة قد تستخدم مقتطفات عند تجاوز حد النص.")
    try:
        items = load_items(get_db_connection, file_id, mode)
    except Exception:
        st.error("تعذّرت قراءة بنك المراجعة. أعد فتح الصفحة لاحقًا.")
        return
    if not items:
        st.info("جهّز البطاقات من الزر أعلاه." if mode == "cards" else "استورد أسئلة سابقة أو ولّد تمارين جديدة لتبدأ التدريب.")
        return
    completed = sum(item["last_outcome"] == 1 for item in items)
    st.progress(completed / len(items), text=f"متقن حاليًا: {completed} من {len(items)}")
    st.caption("البطاقة تعتمد على تقييمك لنفسك؛ التمرين يعتمد على آخر إجابة. الجديد وغير المتقن يظهران في فلتر المراجعة.")
    topics = list(dict.fromkeys(item["topic"] for item in items))
    topic = st.selectbox("تصفية الموضوع", [None, *topics], format_func=lambda value: "كل الموضوعات" if value is None else value,
                         key="review_topic_" + file_id + mode)
    weak_only = st.checkbox("غير المتقن والجديد فقط", key="review_weak_" + file_id + mode)
    feedback = st.session_state.get("review_feedback", {})
    pinned_id = feedback.get("item_id") if feedback.get("mode") == mode else None
    # Keep the just-answered item visible so the weak-only filter cannot hide its grading feedback.
    filtered = [item for item in items if (topic is None or item["topic"] == topic)
                and (not weak_only or item["last_outcome"] != 1 or item["item_id"] == pinned_id)]
    if not filtered:
        st.success("أكملت العناصر المطابقة. ألغِ الفلتر لمراجعتها مرة أخرى.")
        return
    context = hashlib.sha256((file_id + mode + str(topic) + str(weak_only)).encode()).hexdigest()[:16]
    position = st.session_state.get("review_cursor_" + context, 0) % len(filtered)
    item = filtered[position]
    answered = feedback.get("item_id") == item["item_id"] and feedback.get("mode") == mode
    pinned_out = answered and weak_only and item["last_outcome"] == 1
    with st.container(border=True):
        st.text(f"{position + 1} من {len(filtered)} — {item['topic']}")
        st.text(item["prompt"])
        st.caption(f"عدد المراجعات: {item['attempts']} | تقييمات ناجحة: {item['correct_count']}")
        if mode == "cards":
            if st.checkbox("إظهار الإجابة / النص المرجعي", key="review_reveal_" + item["item_id"]):
                st.text(item["answer"])
                if item["explanation"]:
                    st.text(item["explanation"])
                st.text("المصدر: " + item["source"])
                if item["pages"]:
                    st.text("صفحات: " + "، ".join(map(str, item["pages"])))
                if answered:
                    st.success("تم حفظ تقييمك." if feedback["outcome"] else "تم حفظ البطاقة للمراجعة مرة أخرى.")
                    st.button("إعادة تقييم البطاقة", key="review_card_again", on_click=_clear_feedback)
                else:
                    for label, outcome in (("عرفتها", True), ("محتاجة مراجعة", False)):
                        if st.button(label, key="review_rate_" + str(outcome)):
                            _submit_write(get_db_connection, {"type": "event", "event": {
                                "event_id": str(uuid.uuid4()), "item_id": item["item_id"], "mode": mode,
                                "outcome": outcome, "answer_index": None}})
        else:
            for letter, option in zip(qg.LETTERS, item["options"]):
                st.text(letter + ") " + option)
            if answered:
                (st.success if feedback["outcome"] else st.error)("إجابة صحيحة." if feedback["outcome"] else "إجابة غير صحيحة؛ راجع التفسير ثم حاول مرة أخرى.")
                st.text("إجابتك: " + qg.LETTERS[feedback["answer_index"]])
                st.text("الإجابة الصحيحة: " + qg.LETTERS[item["correct_index"]] + ") " + item["answer"])
                st.text(item["explanation"])
                st.button("حاول مرة أخرى", key="review_again", on_click=_clear_feedback)
            else:
                with st.form("review_answer_" + item["item_id"]):
                    choice = st.radio("اختار الإجابة", list(range(4)), format_func=lambda idx: qg.LETTERS[idx], index=None,
                                      key=f"review_pick_{item['item_id']}_{item['attempts']}")
                    submitted = st.form_submit_button("تحقق من الإجابة")
                if submitted:
                    if choice is None:
                        st.warning("اختار إجابة قبل التصحيح.")
                    else:
                        _submit_write(get_db_connection, {"type": "event", "event": {
                            "event_id": str(uuid.uuid4()), "item_id": item["item_id"], "mode": mode,
                            "outcome": choice == item["correct_index"], "answer_index": choice}})
        with st.container(horizontal=True):
            st.button("السابق", key="review_previous", on_click=_move_cursor, args=(context, len(filtered), -1, pinned_out), disabled=len(filtered) < 2)
            st.button("التالي", key="review_next", on_click=_move_cursor, args=(context, len(filtered), 1, pinned_out), disabled=len(filtered) < 2)
