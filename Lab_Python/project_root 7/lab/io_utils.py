"""Чтение и запись CSV (и дополнительных форматов экспорта)."""

from __future__ import annotations

import csv
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Callable, List, Sequence, TextIO, Tuple, Union

from .errors import CsvFormatError, DuplicateIdError, FileAccessError, ValidationError
from .formatting import render_markdown
from .models import Student, parse_grade, parse_student_id
from .processing import top_n

PathLike = Union[str, "os.PathLike[str]"]

#: Читаем utf-8-sig: это UTF-8, но BOM (его ставит Excel) не попадёт в первую ячейку.
READ_ENCODING = "utf-8-sig"
WRITE_ENCODING = "utf-8"
MAX_ERRORS_IN_MESSAGE = 5


def _is_header(row: Sequence[str]) -> bool:
    return bool(row) and row[0].strip().casefold() == "id"


def parse_row(row: Sequence[str]) -> Student:
    """Разбирает одну строку CSV: ``id, name, grade1..gradeN``.

    Raises:
        ValidationError: мало колонок, плохой id/имя/оценка.
    """
    if len(row) < 2:
        raise ValidationError(f"ожидается минимум 2 колонки (id, name), найдено {len(row)}")
    student_id = parse_student_id(row[0])
    grades = []
    for index, cell in enumerate(row[2:], start=1):
        try:
            grades.append(parse_grade(cell))
        except ValidationError as exc:
            raise ValidationError(f"колонка grade{index}: {exc}") from None
    return Student(student_id, row[1], grades)


def parse_rows(numbered_rows: Sequence[Tuple[int, List[str]]]) -> List[Student]:
    """Разбирает строки CSV (с номерами строк) в список студентов.

    Поддерживает файлы с заголовком ``id,name,...`` и без него; полностью пустые
    строки пропускаются. Все ошибки собираются и сообщаются вместе.

    Raises:
        CsvFormatError: неверный заголовок или некорректные строки.
        DuplicateIdError: повторяющиеся id.
    """
    rows = [(n, r) for n, r in numbered_rows if any(cell.strip() for cell in r)]
    if not rows:
        return []
    first_no, first = rows[0]
    if _is_header(first):
        if len(first) < 2 or first[1].strip().casefold() != "name":
            raise CsvFormatError(f"строка {first_no}: заголовок должен начинаться с колонок 'id,name'")
        rows = rows[1:]

    students: List[Student] = []
    errors: List[str] = []
    duplicates: List[str] = []
    seen = {}
    for line_no, row in rows:
        try:
            student = parse_row(row)
        except ValidationError as exc:
            errors.append(f"строка {line_no}: {exc}")
            continue
        if student.id in seen:
            duplicates.append(f"строка {line_no}: id={student.id} уже встречался в строке {seen[student.id]}")
            continue
        seen[student.id] = line_no
        students.append(student)

    if errors:
        raise CsvFormatError(_join_errors(errors))
    if duplicates:
        raise DuplicateIdError(_join_errors(duplicates))
    return students


def _join_errors(errors: Sequence[str]) -> str:
    shown = "; ".join(errors[:MAX_ERRORS_IN_MESSAGE])
    rest = len(errors) - MAX_ERRORS_IN_MESSAGE
    return shown + (f"; ... и ещё {rest}" if rest > 0 else "")


def read_students(path: PathLike) -> List[Student]:
    """Читает студентов из CSV-файла (UTF-8).

    Raises:
        FileAccessError: файл не найден / нет прав / это каталог / ошибка ОС.
        CsvFormatError: неверная кодировка или формат.
        DuplicateIdError: повторяющиеся id.
    """
    file_path = Path(path)
    try:
        with file_path.open("r", encoding=READ_ENCODING, newline="") as handle:
            reader = csv.reader(handle)
            numbered = [(reader.line_num, row) for row in reader]
    except FileNotFoundError:
        raise FileAccessError(f"Файл не найден: {file_path}") from None
    except PermissionError:
        raise FileAccessError(f"Нет прав на чтение файла: {file_path}") from None
    except IsADirectoryError:
        raise FileAccessError(f"Указан каталог, а не файл: {file_path}") from None
    except UnicodeDecodeError:
        raise CsvFormatError(f"Файл '{file_path}' не в кодировке UTF-8") from None
    except csv.Error as exc:
        raise CsvFormatError(f"Файл '{file_path}': ошибка разбора CSV ({exc})") from None
    except OSError as exc:
        raise FileAccessError(f"Не удалось прочитать '{file_path}': {exc.strerror or exc}") from None

    try:
        return parse_rows(numbered)
    except (CsvFormatError, DuplicateIdError) as exc:
        raise type(exc)(f"Файл '{file_path}': {exc}") from None


def dump_students(handle: TextIO, students: Sequence[Student], header: bool = True) -> None:
    """Пишет студентов в открытый текстовый поток как CSV.

    Количество колонок оценок выравнивается по студенту с наибольшим числом оценок.
    """
    width = max((len(s.grades) for s in students), default=0)
    writer = csv.writer(handle, lineterminator="\n")
    if header:
        writer.writerow(["id", "name"] + [f"grade{i}" for i in range(1, width + 1)])
    for s in students:
        cells = [s.id, s.name] + ["" if g is None else g for g in s.grades] + [""] * (width - len(s.grades))
        writer.writerow(cells)


def dump_top(handle: TextIO, students: Sequence[Student], n: int) -> None:
    """Пишет ТОП-N как CSV: id, name, average, grades (оценки через пробел)."""
    writer = csv.writer(handle, lineterminator="\n")
    writer.writerow(["id", "name", "average", "grades"])
    for s in top_n(students, n):
        writer.writerow([s.id, s.name, f"{s.average:.2f}", " ".join(str(g) for g in s.present_grades)])


def _atomic_write(path: PathLike, writer: Callable[[TextIO], None]) -> None:
    """Пишет файл атомарно: сначала во временный файл, затем ``os.replace``.

    Благодаря этому другой процесс (например, веб-сервер) никогда не прочитает
    наполовину записанный файл.
    """
    target = Path(path)
    tmp_name = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding=WRITE_ENCODING, newline="") as handle:
            writer(handle)
        if target.exists():
            shutil.copymode(str(target), tmp_name)
        else:
            os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, str(target))
        tmp_name = None
    except PermissionError:
        raise FileAccessError(f"Нет прав на запись: {target}") from None
    except IsADirectoryError:
        raise FileAccessError(f"Указан каталог, а не файл: {target}") from None
    except OSError as exc:
        raise FileAccessError(f"Не удалось записать '{target}': {exc.strerror or exc}") from None
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def write_students(path: PathLike, students: Sequence[Student], header: bool = True) -> None:
    """Сохраняет студентов в CSV (с заголовком или без)."""
    _atomic_write(path, lambda handle: dump_students(handle, students, header))


def export_top_csv(path: PathLike, students: Sequence[Student], n: int) -> int:
    """Экспортирует ТОП-N в CSV. Возвращает число записанных студентов."""
    count = len(top_n(students, n))
    _atomic_write(path, lambda handle: dump_top(handle, students, n))
    return count


def export_json(path: PathLike, students: Sequence[Student]) -> None:
    """Экспортирует студентов в JSON (дополнительный формат)."""

    def _write(handle: TextIO) -> None:
        json.dump([s.to_dict() for s in students], handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    _atomic_write(path, _write)


def export_markdown(path: PathLike, students: Sequence[Student]) -> None:
    """Экспортирует студентов в Markdown-таблицу (дополнительный формат)."""
    _atomic_write(path, lambda handle: handle.write(render_markdown(students)))
