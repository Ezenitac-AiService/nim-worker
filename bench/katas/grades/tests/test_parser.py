import dataclasses

import pytest

from src.parser import ParseError, Student, parse

HEADER = "name,kor,eng,math\n"


def test_parse_basic_with_spaces_and_blank_lines():
    students = parse(HEADER + " kim , 90, 80 ,70\n\nlee,100,100,100\n")
    assert students == [Student("kim", 90, 80, 70), Student("lee", 100, 100, 100)]


def test_student_is_frozen():
    s = Student("kim", 1, 2, 3)
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.kor = 5


def test_header_only_returns_empty():
    assert parse(HEADER) == []


@pytest.mark.parametrize("bad_line", ["kim,90,80", "kim,90,80,70,60", "kim,90,eighty,70", "kim,90,80,101", "kim,-1,80,70"])
def test_invalid_rows_raise_with_line_number(bad_line):
    text = HEADER + "lee,1,2,3\n" + bad_line + "\n"
    with pytest.raises(ParseError, match="line 3"):
        parse(text)


def test_parse_error_is_value_error():
    assert issubclass(ParseError, ValueError)


def test_line_number_counts_blank_lines():
    with pytest.raises(ParseError, match="line 4"):
        parse(HEADER + "lee,1,2,3\n\nbad\n")
