"""Форматирование данных для вывода: таблица, статистика, Markdown."""

from __future__ import annotations

from typing import List, Sequence

from .models import Student
from .processing import ExtendedStats, GroupStats

EMPTY_CELL = "-"


def format_average(value: float) -> str:
    """Средний балл с двумя знаками после запятой."""
    return f"{value:.2f}"


def format_grades_inline(student: Student) -> str:
    """Оценки одной строкой через пробел (пропуски - прочерк)."""
    return " ".join(EMPTY_CELL if g is None else str(g) for g in student.grades)


def format_table(students: Sequence[Student]) -> str:
    """Таблица с выровненными столбцами: ID, ФИО, каждая оценка, средний балл."""
    if not students:
        return "Список студентов пуст."
    grade_cols = max(len(s.grades) for s in students)
    headers = ["ID", "ФИО"] + [f"Оц{i}" for i in range(1, grade_cols + 1)] + ["Средн."]
    rows: List[List[str]] = []
    for s in students:
        cells = [str(s.id), s.name]
        cells += [EMPTY_CELL if g is None else str(g) for g in s.grades]
        cells += [EMPTY_CELL] * (grade_cols - len(s.grades))
        cells.append(format_average(s.average))
        rows.append(cells)
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]

    def line(cells: Sequence[str]) -> str:
        parts = [c.ljust(w) if i == 1 else c.rjust(w) for i, (c, w) in enumerate(zip(cells, widths))]
        return "| " + " | ".join(parts) + " |"

    separator = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    return "\n".join([separator, line(headers), separator, *(line(r) for r in rows), separator])


def format_stats(stats: GroupStats) -> str:
    """Текстовый отчёт по группе."""
    if stats.count == 0:
        return "Статистика: в группе нет студентов."
    lines = [
        f"Студентов в группе: {stats.count}",
        f"Общий средний балл: {format_average(stats.overall_avg)}",
    ]
    if stats.best is not None:
        lines.append(f"Лучший студент: {stats.best.name} (id={stats.best.id}), средний {format_average(stats.best.average)}")
    if stats.worst is not None:
        lines.append(f"Худший студент: {stats.worst.name} (id={stats.worst.id}), средний {format_average(stats.worst.average)}")
    return "\n".join(lines)


def format_extended(stats: ExtendedStats) -> str:
    """Текстовый отчёт: медиана, мода, распределение оценок."""
    if stats.total_grades == 0:
        return "Оценок пока нет."
    median = f"{stats.median:g}" if stats.median is not None else EMPTY_CELL
    lines = [
        f"Всего оценок: {stats.total_grades}",
        f"Медиана: {median}",
        f"Мода: {', '.join(map(str, stats.modes))}",
        "Распределение оценок:",
    ]
    for label, count in stats.distribution.items():
        lines.append(f"  {label:>6}: {'#' * count} ({count})")
    return "\n".join(lines)


def render_markdown(students: Sequence[Student]) -> str:
    """Markdown-таблица студентов."""
    grade_cols = max((len(s.grades) for s in students), default=0)
    headers = ["id", "ФИО"] + [f"grade{i}" for i in range(1, grade_cols + 1)] + ["average"]
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(headers)) + "|"]
    for s in students:
        cells = [str(s.id), s.name.replace("|", "\\|")]
        cells += ["" if g is None else str(g) for g in s.grades]
        cells += [""] * (grade_cols - len(s.grades))
        cells.append(format_average(s.average))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
