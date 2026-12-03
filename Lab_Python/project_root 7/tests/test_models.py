import pytest

from lab.errors import StudentAppError, ValidationError
from lab.models import (
    Student,
    parse_grade,
    parse_grades_line,
    parse_student_id,
    validate_name,
)


@pytest.mark.parametrize(
    "raw, expected",
    [("85", 85), (" 7 ", 7), ("0", 0), ("100", 100), (50, 50), (None, None), ("", None), ("-", None), ("_", None), ("  ", None)],
)
def test_parse_grade_valid(raw, expected):
    assert parse_grade(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "7.5", "-1", "101", "1e2", True, 3.5, [1]])
def test_parse_grade_invalid(raw):
    with pytest.raises(ValidationError):
        parse_grade(raw)


@pytest.mark.parametrize("raw, expected", [("1", 1), (" 42 ", 42), (7, 7)])
def test_parse_student_id_valid(raw, expected):
    assert parse_student_id(raw) == expected


@pytest.mark.parametrize("raw", ["", "x", "0", "-5", "1.5", None, True])
def test_parse_student_id_invalid(raw):
    with pytest.raises(ValidationError):
        parse_student_id(raw)


def test_validate_name_normalizes_spaces():
    assert validate_name("  Иванов   Иван ") == "Иванов Иван"


@pytest.mark.parametrize("raw", ["", "   ", "a\nb", "x" * 101, None, 5])
def test_validate_name_invalid(raw):
    with pytest.raises(ValidationError):
        validate_name(raw)


def test_student_average_ignores_missing():
    assert Student(1, "A", [100, None, 50]).average == 75.0


def test_student_average_empty_is_zero():
    assert Student(1, "A", []).average == 0.0
    assert Student(1, "A", [None, None]).average == 0.0


def test_student_zero_grade_counts():
    assert Student(1, "A", [0, 100]).average == 50.0


def test_student_trailing_missing_trimmed_but_inner_kept():
    assert Student(1, "A", [None, 90, None, None]).grades == [None, 90]


def test_student_validates_on_creation():
    with pytest.raises(ValidationError):
        Student(0, "A", [])
    with pytest.raises(ValidationError):
        Student(1, "", [])
    with pytest.raises(ValidationError):
        Student(1, "A", [101])


def test_validation_error_is_app_error():
    assert issubclass(ValidationError, StudentAppError)


def test_to_dict_rounds_average():
    assert Student(1, "A", [1, 2, 2]).to_dict() == {"id": 1, "name": "A", "grades": [1, 2, 2], "average": 1.67}


@pytest.mark.parametrize(
    "line, expected",
    [
        ("90 80 70", [90, 80, 70]),
        ("90, 80, 70", [90, 80, 70]),
        ("90 - 70", [90, None, 70]),
        ("90,,70", [90, None, 70]),
        ("-, 90", [None, 90]),
        ("90 -", [90]),
        ("", []),
        ("   ", []),
    ],
)
def test_parse_grades_line(line, expected):
    assert parse_grades_line(line) == expected


def test_parse_grades_line_invalid():
    with pytest.raises(ValidationError):
        parse_grades_line("90 abc")
    with pytest.raises(ValidationError):
        parse_grades_line("90 150")
