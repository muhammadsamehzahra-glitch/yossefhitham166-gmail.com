from datetime import date


def exam_date_minimum(exam_date: date, today: date) -> date:
    """Allow editing legacy past exam dates without violating date_input bounds."""
    return min(exam_date, today)
