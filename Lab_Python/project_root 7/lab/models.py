"""Модель данных: студент и функции разбора/валидации отдельных значений."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from .errors import ValidationError

MIN_GRADE = 0
MAX_GRADE = 100
MAX_NAME_LENGTH = 100

#: Значения, которые трактуются как «оценки нет» (пустая отметка).
EMPTY_GRADE_TOKENS = frozenset({"", "-", "—", "–", "_", "none", "null", "n/a", "н/д"})

_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_SPACES = re.compile(r"\s+")


def parse_student_id(raw: Any) -> int:
    """Преобразует значение в положительный целый id.

    Raises:
        ValidationError: если значение не целое или не положительное.
    """
    if isinstance(raw, bool):
        raise ValidationError(f"ID должен быть целым числом, получено: {raw!r}")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        try:
            value = int(raw.strip())
        except ValueError:
            raise ValidationError(f"ID должен быть целым числом, получено: '{raw}'") from None
    else:
        raise ValidationError(f"ID должен быть целым числом, получено: {raw!r}")
    if value <= 0:
        raise ValidationError(f"ID должен быть положительным, получено: {value}")
    return value


def validate_name(raw: Any) -> str:
    """Проверяет и нормализует ФИО (обрезает края, схлопывает пробелы).

    Raises:
        ValidationError: пустое имя, слишком длинное или с управляющими символами.
    """
    if not isinstance(raw, str):
        raise ValidationError(f"ФИО должно быть строкой, получено: {raw!r}")
    if _CONTROL_CHARS.search(raw):
        raise ValidationError("ФИО содержит недопустимые управляющие символы")
    name = _SPACES.sub(" ", raw).strip()
    if not name:
        raise ValidationError("ФИО не может быть пустым")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(f"ФИО длиннее {MAX_NAME_LENGTH} символов")
    return name


def parse_grade(raw: Any) -> Optional[int]:
    """Разбирает одну оценку.

    ``None``, пустая строка, ``-``, ``_`` и т. п. означают отсутствие оценки (``None``).

    Raises:
        ValidationError: не целое число или вне диапазона 0..100.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValidationError(f"Оценка должна быть целым числом, получено: {raw!r}")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str):
        text = raw.strip()
        if text.casefold() in EMPTY_GRADE_TOKENS:
            return None
        try:
            value = int(text)
        except ValueError:
            raise ValidationError(f"Оценка '{raw}' не является целым числом") from None
    else:
        raise ValidationError(f"Оценка должна быть целым числом, получено: {raw!r}")
    if not MIN_GRADE <= value <= MAX_GRADE:
        raise ValidationError(f"Оценка {value} вне диапазона {MIN_GRADE}..{MAX_GRADE}")
    return value


def normalize_grades(values: Iterable[Any]) -> List[Optional[int]]:
    """Разбирает последовательность оценок; хвостовые пропуски отбрасываются."""
    grades = [parse_grade(v) for v in values]
    while grades and grades[-1] is None:
        grades.pop()
    return grades


def parse_grades_line(line: str) -> List[Optional[int]]:
    """Разбирает строку оценок из консоли или веб-формы.

    Разделитель - запятая (если она есть в строке) либо пробелы. Пустая отметка
    записывается как ``-``/``_`` или пустое место между запятыми: ``"90, , 75"``,
    ``"90 - 75"``. Пустая строка означает «оценок нет».
    """
    if not line.strip():
        return []
    tokens = line.split(",") if "," in line else line.split()
    return normalize_grades(tokens)


@dataclass
class Student:
    """Студент: id, ФИО и список оценок (``None`` - оценка отсутствует).

    Данные проверяются при создании, поэтому некорректный ``Student`` создать нельзя.
    Хвостовые пропуски в ``grades`` отбрасываются (они не несут информации).
    """

    id: int
    name: str
    grades: List[Optional[int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.id = parse_student_id(self.id)
        self.name = validate_name(self.name)
        self.grades = normalize_grades(self.grades)

    @property
    def present_grades(self) -> List[int]:
        """Только имеющиеся оценки (без пропусков)."""
        return [g for g in self.grades if g is not None]

    @property
    def average(self) -> float:
        """Средний балл по имеющимся оценкам; для пустого набора - 0.0."""
        present = self.present_grades
        return sum(present) / len(present) if present else 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Представление для JSON (веб-API, экспорт)."""
        return {
            "id": self.id,
            "name": self.name,
            "grades": list(self.grades),
            "average": round(self.average, 2),
        }
