"""اختبارات خطة المذاكرة النقية: تواريخ الامتحانات، الموضوعات الضعيفة، وبطاقات المراجعة."""
import unittest
from datetime import date

import study_plan


TODAY = date(2026, 12, 10)


def course(course_id, name, days):
    return {'id': course_id, 'name': name, 'exam_date': TODAY.fromordinal(TODAY.toordinal() + days)}


def attempt(course_id, topic, correct, asked):
    questions = [{'question': 'q', 'topic': topic, 'correct_index': 0} for _ in range(asked)]
    return {'course_id': course_id, 'questions': questions, 'answers': [0 if i < correct else 1
                                                                      for i in range(asked)]}


class BuildStudyPlanTests(unittest.TestCase):
    def test_past_exams_are_excluded_and_upcoming_sorted_by_urgency(self):
        plans = study_plan.build_study_plan(
            [course('c1', 'Later', 9), course('c2', 'Tomorrow', 1), course('c3', 'Past', -1)],
            [], {}, today=TODAY)
        self.assertEqual([(p['course_id'], p['days_left']) for p in plans], [('c2', 1), ('c1', 9)])

    def test_same_day_is_upcoming_and_sorted_by_name(self):
        plans = study_plan.build_study_plan(
            [course('b', 'Beta', 0), course('a', 'Alpha', 0)], [], {}, today=TODAY)
        self.assertEqual([p['name'] for p in plans], ['Alpha', 'Beta'])
        self.assertEqual([p['days_left'] for p in plans], [0, 0])

    def test_weak_topics_are_ranked_and_capped(self):
        attempts = [
            attempt('c1', 'Strong', 3, 3),
            attempt('c1', 'Weak', 1, 4),
            attempt('c1', 'Medium', 1, 2),
            attempt('c1', 'Also weak', 0, 1),
            attempt('c2', 'Other course', 0, 1),
        ]
        plans = study_plan.build_study_plan([course('c1', 'Course', 5)], attempts, {}, today=TODAY)
        weak = plans[0]['weak_topics']
        self.assertEqual([t['topic'] for t in weak], ['Also weak', 'Weak', 'Medium'])
        self.assertNotIn('Other course', [t['topic'] for t in weak])
        self.assertEqual(weak[0], {'topic': 'Also weak', 'correct': 0, 'asked': 1})

    def test_review_summary_is_attached_per_course(self):
        summary = {'c1': {'cards_total': 8, 'cards_needs_review': 3}}
        plans = study_plan.build_study_plan([course('c1', 'Course', 2), course('c2', 'Empty', 3)],
                                            [], summary, today=TODAY)
        self.assertEqual((plans[0]['cards_total'], plans[0]['cards_needs_review']), (8, 3))
        self.assertEqual((plans[1]['cards_total'], plans[1]['cards_needs_review']), (0, 0))

    def test_missing_attempt_fields_do_not_break_the_plan(self):
        attempts = [{'course_id': 'c1', 'questions': [None, {'topic': None}, {'topic': 'T'}], 'answers': None}]
        plans = study_plan.build_study_plan([course('c1', 'Course', 1)], attempts, {}, today=TODAY)
        self.assertEqual(plans[0]['weak_topics'], [])

    def test_empty_course_list_has_no_plan(self):
        self.assertEqual(study_plan.build_study_plan([], [], {}, today=TODAY), [])


if __name__ == '__main__':
    unittest.main()
