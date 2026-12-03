"""Чистые функции обработки списка студентов (исходные списки не изменяются)."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence

from .errors import DuplicateIdError, StudentNotFoundError, ValidationError
from .models import Student, normalize_grades, validate_name

SORT_KEYS = ("avg", "name", "id")

#: Интервалы для распределения оценок.
DISTRIBUTION_BINS = ((0, 59), (60, 69), (70, 79), (80, 89), (90, 100))


@dataclass(frozen=True)
class GroupStats:
    """Статистика группы."""

    count: int
    overall_avg: float
    best: Optional[Student]
    worst: Optional[Student]


@dataclass(frozen=True)
class ExtendedStats:
    """Дополнительная статистика по всем оценкам группы."""

    total_grades: int
    median: Optional[float]
    modes: List[int]
    distribution: Dict[str, int]


def find_student(students: Sequence[Student], student_id: int) -> Student:
    """Возвращает студента по id.

    Raises:
        StudentNotFoundError: если студента нет.
    """
    for student in students:
        if student.id == student_id:
            return student
    raise StudentNotFoundError(f"Студент с id={student_id} не найден")


def next_free_id(students: Sequence[Student]) -> int:
    """Наименьший id больше максимального существующего (для пустого списка - 1)."""
    return max((s.id for s in students), default=0) + 1


def add_student(students: Sequence[Student], student: Student) -> List[Student]:
    """Возвращает новый список с добавленным студентом.

    Raises:
        DuplicateIdError: если id уже занят.
    """
    if any(s.id == student.id for s in students):
        raise DuplicateIdError(f"Студент с id={student.id} уже существует")
    return [*students, student]


def remove_student(students: Sequence[Student], student_id: int) -> List[Student]:
    """Возвращает новый список без студента с указанным id."""
    find_student(students, student_id)
    return [s for s in students if s.id != student_id]


def update_grades(students: Sequence[Student], student_id: int, grades: Sequence[Optional[int]]) -> List[Student]:
    """Возвращает новый список, где у студента заменён список оценок."""
    find_student(students, student_id)
    new_grades = normalize_grades(grades)
    return [replace(s, grades=new_grades) if s.id == student_id else s for s in students]


def update_name(students: Sequence[Student], student_id: int, name: str) -> List[Student]:
    """Возвращает новый список, где у студента заменено ФИО."""
    find_student(students, student_id)
    new_name = validate_name(name)
    return [replace(s, name=new_name) if s.id == student_id else s for s in students]


def sort_students(students: Sequence[Student], key: str = "avg") -> List[Student]:
    """Сортировка: ``avg`` - по убыванию среднего, затем по имени; ``name``; ``id``.

    Используется устойчивая сортировка ``sorted`` с составным ключом.

    Raises:
        ValidationError: неизвестный ключ.
    """
    key = key.strip().casefold()
    if key == "avg":
        return sorted(students, key=lambda s: (-s.average, s.name.casefold(), s.id))
    if key == "name":
        return sorted(students, key=lambda s: (s.name.casefold(), s.id))
    if key == "id":
        return sorted(students, key=lambda s: s.id)
    raise ValidationError(f"Неизвестный ключ сортировки '{key}'. Допустимо: {', '.join(SORT_KEYS)}")


def filter_students(
    students: Sequence[Student],
    name_contains: Optional[str] = None,
    min_avg: Optional[float] = None,
    max_avg: Optional[float] = None,
) -> List[Student]:
    """Фильтрует по подстроке в ФИО (без учёта регистра) и диапазону среднего балла."""
    needle = name_contains.strip().casefold() if name_contains else ""
    return [
        s
        for s in students
        if (not needle or needle in s.name.casefold())
        and (min_avg is None or s.average >= min_avg)
        and (max_avg is None or s.average <= max_avg)
    ]


def top_n(students: Sequence[Student], n: int) -> List[Student]:
    """N лучших студентов по среднему баллу.

    Raises:
        ValidationError: если N не положительное целое.
    """
    if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
        raise ValidationError(f"N должно быть положительным целым числом, получено: {n!r}")
    return sort_students(students, "avg")[:n]


def group_stats(students: Sequence[Student]) -> GroupStats:
    """Число студентов, общий средний по всем оценкам, лучший и худший студент.

    Общий средний считается по всем имеющимся оценкам группы (а не как среднее
    средних). Для пустой группы - 0.0, best и worst равны ``None``.
    """
    all_grades = [g for s in students for g in s.present_grades]
    overall = sum(all_grades) / len(all_grades) if all_grades else 0.0
    ranking = sort_students(students, "avg")
    return GroupStats(
        count=len(students),
        overall_avg=overall,
        best=ranking[0] if ranking else None,
        worst=ranking[-1] if ranking else None,
    )


def extended_stats(students: Sequence[Student]) -> ExtendedStats:
    """Медиана, мода (все значения с максимальной частотой) и распределение оценок."""
    grades = [g for s in students for g in s.present_grades]
    distribution = {
        f"{low}-{high}": sum(1 for g in grades if low <= g <= high) for low, high in DISTRIBUTION_BINS
    }
    return ExtendedStats(
        total_grades=len(grades),
        median=statistics.median(grades) if grades else None,
        modes=sorted(statistics.multimode(grades)) if grades else [],
        distribution=distribution,
    )
