"""Build a short study plan from exam dates, weak quiz topics and cards marked for review."""
import sqlite3
from datetime import date

import streamlit as st

import quiz_generation as qg
from app_logic import isolate_bidi

MAX_WEAK_TOPICS = 3


def build_study_plan(courses, attempts, review_summary, today=None):
    """Return upcoming courses sorted by urgency, each with what to review now.

    Pure and provider-free: only recorded exam dates, quiz topic results and card ratings feed it.
    """
    today = today or date.today()
    stats = qg.topic_stats(attempts)
    plans = []
    for course in courses:
        days_left = (course["exam_date"] - today).days
        if days_left < 0:
            continue
        weak_topics = [
            {"topic": topic, "correct": correct, "asked": asked}
            for course_id, topic, correct, asked in stats
            if course_id == course["id"]
        ][:MAX_WEAK_TOPICS]
        cards = review_summary.get(course["id"]) or {}
        plans.append({
            "course_id": course["id"],
            "name": course["name"],
            "days_left": days_left,
            "weak_topics": weak_topics,
            "cards_needs_review": cards.get("cards_needs_review", 0),
            "cards_total": cards.get("cards_total", 0),
        })
    return sorted(plans, key=lambda plan: (plan["days_left"], plan["name"]))


def show_study_plan_page(courses, get_db_connection, review_summary=None):
    st.header("🗓️ خطة المذاكرة")
    st.caption("خطة قصيرة تتحدّث مع تقدّمك: الأيام الباقية، الموضوعات الضعيفة في الاختبارات، "
               "والبطاقات المعلّمة «محتاجة مراجعة». لا تُرسل شيئًا إلى مزود النموذج.")
    if not courses:
        st.info("أضف مقررًا وموعد امتحانه أولًا من صفحة المقررات.")
        return
    try:
        attempts = qg.load_performance(get_db_connection)
    except sqlite3.Error:
        st.error("⚠️ تعذّرت قراءة نتائج الاختبارات لبناء الخطة. أعد فتح الصفحة لاحقًا.")
        return
    plans = build_study_plan(courses, attempts, review_summary or {})
    if not plans:
        st.info("كل الامتحانات المسجلة انتهت. أضف مقررًا بموعد قادم لتظهر خطة المذاكرة.")
        return
    for plan in plans:
        with st.container(border=True):
            st.text(isolate_bidi(plan["name"]) + " — " + qg.exam_days_text(plan["days_left"]))
            if plan["weak_topics"]:
                st.text("راجع هذه الموضوعات أولًا:")
                for topic in plan["weak_topics"]:
                    st.text("• " + topic["topic"] + " — صحّحت " + str(topic["correct"])
                            + " من " + str(topic["asked"]))
            if plan["cards_needs_review"]:
                st.text("بطاقات معلّمة «محتاجة مراجعة»: " + str(plan["cards_needs_review"]))
            if not plan["weak_topics"] and not plan["cards_needs_review"]:
                st.caption("مفيش بيانات كفاية لترتيب المراجعة. ابدأ باختبار تشخيصي أو جهّز "
                           "بطاقات من المحاضرة، وستظهر الخطة بعد أول نتيجة.")
