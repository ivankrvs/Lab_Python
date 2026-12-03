import pytest

from lab.errors import DuplicateIdError, StudentNotFoundError, ValidationError
from lab.models import Student
from lab.processing import (
    add_student,
    extended_stats,
    filter_students,
    find_student,
    group_stats,
    next_free_id,
    remove_student,
    sort_students,
    top_n,
    update_grades,
    update_name,
)


def test_add_student_returns_new_list(sample_students):
    result = add_student(sample_students, Student(6, "Новый", [50]))
    assert len(result) == 6 and len(sample_students) == 5


def test_add_duplicate_id(sample_students):
    with pytest.raises(DuplicateIdError):
        add_student(sample_students, Student(3, "Дубль", []))


def test_remove_student(sample_students):
    result = remove_student(sample_students, 2)
    assert [s.id for s in result] == [1, 3, 4, 5]
    assert len(sample_students) == 5


def test_remove_missing(sample_students):
    with pytest.raises(StudentNotFoundError):
        remove_student(sample_students, 99)


def test_update_grades_with_missing_marks(sample_students):
    result = update_grades(sample_students, 1, [None, 50, None, 70])
    assert find_student(result, 1).grades == [None, 50, None, 70]
    assert find_student(sample_students, 1).grades == [78, 85, 90]


def test_update_grades_missing_student(sample_students):
    with pytest.raises(StudentNotFoundError):
        update_grades(sample_students, 42, [1])


def test_update_grades_invalid_value(sample_students):
    with pytest.raises(ValidationError):
        update_grades(sample_students, 1, [500])


def test_update_name(sample_students):
    result = update_name(sample_students, 5, "  Петрова   Мария ")
    assert find_student(result, 5).name == "Петрова Мария"


def test_next_free_id(sample_students):
    assert next_free_id(sample_students) == 6
    assert next_free_id([]) == 1


def test_sort_by_avg_desc_then_name():
    students = [Student(1, "Борис", [80]), Student(2, "Анна", [80]), Student(3, "Вера", [90])]
    assert [s.name for s in sort_students(students, "avg")] == ["Вера", "Анна", "Борис"]


def test_sort_by_name_case_insensitive():
    students = [Student(1, "борис"), Student(2, "Анна"), Student(3, "Вера")]
    assert [s.name for s in sort_students(students, "name")] == ["Анна", "борис", "Вера"]


def test_sort_by_id(sample_students):
    shuffled = list(reversed(sample_students))
    assert [s.id for s in sort_students(shuffled, "id")] == [1, 2, 3, 4, 5]


def test_sort_unknown_key(sample_students):
    with pytest.raises(ValidationError):
        sort_students(sample_students, "weight")


def test_filter_by_name_and_avg(sample_students):
    assert [s.id for s in filter_students(sample_students, "анна")] == [3]
    assert [s.id for s in filter_students(sample_students, min_avg=90)] == [3, 4]
    assert [s.id for s in filter_students(sample_students, "иванов", max_avg=70)] == [2]
    assert len(filter_students(sample_students)) == 5


def test_top_n(sample_students):
    assert [s.id for s in top_n(sample_students, 2)] == [4, 3]
    assert len(top_n(sample_students, 100)) == 5


@pytest.mark.parametrize("n", [0, -1, "3", True])
def test_top_n_invalid(sample_students, n):
    with pytest.raises(ValidationError):
        top_n(sample_students, n)


def test_group_stats(sample_students):
    stats = group_stats(sample_students)
    assert stats.count == 5
    # все оценки: 78+85+90+65+70+0+92+88+95+100+90+80 = 933, оценок 12
    assert stats.overall_avg == pytest.approx(933 / 12)
    assert stats.best.id == 4
    assert stats.worst.id == 2


def test_group_stats_empty():
    stats = group_stats([])
    assert (stats.count, stats.overall_avg, stats.best, stats.worst) == (0, 0.0, None, None)


def test_group_stats_students_without_grades():
    stats = group_stats([Student(1, "A"), Student(2, "B")])
    assert stats.overall_avg == 0.0 and stats.count == 2


def test_extended_stats(sample_students):
    stats = extended_stats(sample_students)
    assert stats.total_grades == 12
    assert stats.median == 86.5
    assert stats.modes == [90]
    assert sum(stats.distribution.values()) == 12
    assert stats.distribution["90-100"] == 5


def test_extended_stats_empty():
    stats = extended_stats([])
    assert stats.median is None and stats.modes == [] and stats.total_grades == 0
