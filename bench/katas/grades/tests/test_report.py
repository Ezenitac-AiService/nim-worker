import pytest

from src.parser import Student
from src.report import average, grade, rank, summary


def test_average_rounds_to_one_decimal():
    assert average(Student("kim", 90, 85, 80)) == 85.0
    assert average(Student("lee", 100, 90, 91)) == 93.7


@pytest.mark.parametrize("avg, expected", [(90, "A"), (89.9, "B"), (80, "B"), (70, "C"), (60, "D"), (59.9, "F")])
def test_grade_boundaries(avg, expected):
    assert grade(avg) == expected


def test_rank_ties_skip_next_and_sort_names():
    students = [Student("park", 80, 80, 80), Student("lee", 90, 90, 90), Student("kim", 90, 90, 90), Student("choi", 70, 70, 70)]
    assert rank(students) == [("kim", 1), ("lee", 1), ("park", 3), ("choi", 4)]


def test_summary():
    students = [Student("kim", 90, 90, 90), Student("lee", 90, 90, 90), Student("park", 70, 70, 71)]
    assert summary(students) == {"count": 3, "class_average": 83.4, "top": ["kim", "lee"]}


def test_summary_empty():
    assert summary([]) == {"count": 0, "class_average": 0.0, "top": []}
