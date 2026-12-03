"""Консольное меню (CLI). Запуск: ``python -m lab.main``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence

from .errors import StudentAppError, ValidationError
from .formatting import format_extended, format_stats, format_table
from .io_utils import export_json, export_markdown, export_top_csv
from .models import Student, parse_grades_line, parse_student_id
from .processing import (
    add_student,
    extended_stats,
    filter_students,
    find_student,
    group_stats,
    next_free_id,
    remove_student,
    sort_students,
    update_grades,
)
from .storage import StudentStore

DEFAULT_CSV = os.environ.get("STUDENTS_CSV", "data/students.csv")
DEFAULT_TOP_OUT = "top.csv"
DEFAULT_WEB_PORT = 8000

MENU_TEXT = """
================ Студенты и оценки ================
 1. Загрузить из CSV
 2. Сохранить в CSV
 3. Показать всех студентов
 4. Добавить студента
 5. Удалить студента по id
 6. Обновить оценки по id
 7. Статистика по группе
 8. Экспорт ТОП-N в CSV
 9. Сортировка (avg|name|id) и показ
10. Фильтр (имя / средний балл)
11. Расширенная статистика (медиана, мода, распределение)
12. Экспорт в JSON / Markdown
 0. Выход
===================================================""".strip("\n")

GRADES_HINT = (
    "Оценки 0..100 через пробел или запятую; пустая отметка - '-' "
    "(или пустое место между запятыми); Enter - без оценок: "
)


def _ask(prompt: str) -> str:
    """Читает строку пользователя (``input`` вызывается динамически - удобно для monkeypatch)."""
    return input(prompt).strip()


def _parse_positive_int(raw: str, what: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        raise ValidationError(f"{what} должно быть целым числом, получено: '{raw}'") from None
    if value <= 0:
        raise ValidationError(f"{what} должно быть положительным, получено: {value}")
    return value


def _parse_optional_float(raw: str, what: str) -> Optional[float]:
    if not raw:
        return None
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        raise ValidationError(f"{what} должен быть числом, получено: '{raw}'") from None


def action_load(store: StudentStore) -> None:
    raw = _ask(f"Путь к CSV [{store.path or DEFAULT_CSV}]: ")
    path = raw or store.path or DEFAULT_CSV
    students = store.load(path)
    print(f"Загружено студентов: {len(students)} (файл: {path})")


def action_save(store: StudentStore) -> None:
    raw = _ask(f"Сохранить в [{store.path or 'укажите путь'}]: ")
    target = store.save(raw or None)
    print(f"Сохранено студентов: {len(store.students)} (файл: {target})")


def action_show(store: StudentStore) -> None:
    print(format_table(store.students))


def action_add(store: StudentStore) -> None:
    suggested = next_free_id(store.students)
    raw_id = _ask(f"ID (Enter - автоматически {suggested}): ")
    student_id = parse_student_id(raw_id) if raw_id else suggested
    name = _ask("ФИО: ")
    grades = parse_grades_line(_ask(GRADES_HINT))
    student = Student(student_id, name, grades)
    store.update(lambda current: add_student(current, student))
    print(f"Студент добавлен: {student.name} (id={student.id})")


def action_delete(store: StudentStore) -> None:
    student_id = parse_student_id(_ask("ID студента для удаления: "))
    store.update(lambda current: remove_student(current, student_id))
    print(f"Студент id={student_id} удалён.")


def action_update_grades(store: StudentStore) -> None:
    student_id = parse_student_id(_ask("ID студента: "))
    current = find_student(store.students, student_id)
    shown = " ".join("-" if g is None else str(g) for g in current.grades) or "нет оценок"
    print(f"{current.name}: текущие оценки: {shown}")
    grades = parse_grades_line(_ask(GRADES_HINT))
    store.update(lambda students: update_grades(students, student_id, grades))
    print("Оценки обновлены.")


def action_stats(store: StudentStore) -> None:
    print(format_stats(group_stats(store.students)))


def action_export_top(store: StudentStore) -> None:
    n = _parse_positive_int(_ask("Сколько лучших студентов экспортировать (N): "), "N")
    path = _ask(f"Файл для экспорта [{DEFAULT_TOP_OUT}]: ") or DEFAULT_TOP_OUT
    count = export_top_csv(path, store.students, n)
    print(f"Экспортировано студентов: {count} (файл: {path})")


def action_sort(store: StudentStore) -> None:
    key = _ask("Ключ сортировки avg|name|id [avg]: ") or "avg"
    print(format_table(sort_students(store.students, key)))


def action_filter(store: StudentStore) -> None:
    needle = _ask("Подстрока в ФИО (Enter - пропустить): ")
    min_avg = _parse_optional_float(_ask("Минимальный средний балл (Enter - пропустить): "), "Минимальный балл")
    max_avg = _parse_optional_float(_ask("Максимальный средний балл (Enter - пропустить): "), "Максимальный балл")
    found = filter_students(store.students, needle, min_avg, max_avg)
    print(format_table(found) if found else "Ничего не найдено.")


def action_extended(store: StudentStore) -> None:
    print(format_extended(extended_stats(store.students)))


def action_export_other(store: StudentStore) -> None:
    fmt = _ask("Формат json|md [json]: ").casefold() or "json"
    if fmt not in ("json", "md"):
        raise ValidationError(f"Неизвестный формат '{fmt}'. Допустимо: json, md")
    path = _ask(f"Файл [students.{fmt}]: ") or f"students.{fmt}"
    (export_json if fmt == "json" else export_markdown)(path, store.students)
    print(f"Экспортировано: {path}")


ACTIONS: Dict[str, Callable[[StudentStore], None]] = {
    "1": action_load,
    "2": action_save,
    "3": action_show,
    "4": action_add,
    "5": action_delete,
    "6": action_update_grades,
    "7": action_stats,
    "8": action_export_top,
    "9": action_sort,
    "10": action_filter,
    "11": action_extended,
    "12": action_export_other,
}


def _sync(store: StudentStore, last_reported: Optional[str]) -> Optional[str]:
    """Подтягивает внешние изменения файла; возвращает последнюю показанную ошибку."""
    if store.refresh_if_changed():
        print("[Данные обновлены: файл изменён другим приложением]")
    elif store.last_error and store.last_error != last_reported:
        print(f"[Внимание: файл изменён вне приложения, но содержит ошибки: {store.last_error}]")
        return store.last_error
    return last_reported


def run_menu(store: StudentStore) -> None:
    """Главный цикл меню. Любые ошибки выводятся сообщением, программа не падает."""
    reported: Optional[str] = None
    while True:
        reported = _sync(store, reported)
        print(MENU_TEXT)
        try:
            choice = _ask("Выберите пункт: ")
        except (EOFError, KeyboardInterrupt):
            print("\nВвод завершён. До свидания!")
            return
        if choice == "0":
            print("До свидания!")
            return
        action = ACTIONS.get(choice)
        if action is None:
            print(f"Неизвестный пункт меню: '{choice}'. Введите число от 0 до {len(ACTIONS)}.")
            continue
        reported = _sync(store, reported)  # файл мог измениться, пока пользователь вводил номер пункта
        try:
            action(store)
        except StudentAppError as exc:
            print(f"Ошибка: {exc}")
        except EOFError:
            print("\nВвод завершён. До свидания!")
            return
        except KeyboardInterrupt:
            print("\nОперация отменена.")
        except Exception as exc:  # последний рубеж: приложение не должно падать
            print(f"Непредвиденная ошибка: {type(exc).__name__}: {exc}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m lab.main", description="Студенты и оценки (CSV)")
    parser.add_argument("--load", "-l", default=DEFAULT_CSV, metavar="CSV", help=f"рабочий CSV-файл (по умолчанию {DEFAULT_CSV})")
    parser.add_argument("--save", metavar="CSV", help="сохранить копию данных в этот CSV")
    parser.add_argument("--top", type=int, metavar="N", help="экспортировать ТОП-N студентов в CSV")
    parser.add_argument(
        "--top-out", default=DEFAULT_TOP_OUT, metavar="CSV", help=f"файл для --top (по умолчанию {DEFAULT_TOP_OUT})"
    )
    parser.add_argument("--menu", action="store_true", help="открыть меню даже после --save/--top")
    parser.add_argument("--no-autosave", action="store_true", help="не записывать каждое изменение в файл автоматически")
    parser.add_argument(
        "--web",
        nargs="?",
        const=DEFAULT_WEB_PORT,
        type=int,
        metavar="PORT",
        help=f"запустить веб-интерфейс на порту PORT (по умолчанию {DEFAULT_WEB_PORT})",
    )
    return parser


def _configure_console() -> None:
    """Просим консоль выводить UTF-8 (актуально для Windows)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Точка входа. Возвращает код возврата процесса."""
    _configure_console()
    args = build_parser().parse_args(argv)
    batch = args.save is not None or args.top is not None
    store = StudentStore(autosave=not args.no_autosave)

    path = Path(args.load)
    try:
        if not path.exists():
            print(f"Файл '{path}' не найден: начат пустой список, файл будет создан при первом изменении.")
        store.load(path, missing_ok=True)
        print(f"Рабочий файл: {path} (студентов: {len(store.students)})")
    except StudentAppError as exc:
        print(f"Ошибка: {exc}")
        if batch:
            return 1
        print("Начат пустой список без привязки к файлу (исходный файл не будет изменён). Используйте пункт 1.")
        store = StudentStore(autosave=not args.no_autosave)

    if batch:
        try:
            if args.save is not None:
                store.save(args.save)
                print(f"Данные сохранены: {args.save}")
            if args.top is not None:
                count = export_top_csv(args.top_out, store.students, args.top)
                print(f"ТОП-{args.top}: экспортировано {count} в {args.top_out}")
        except StudentAppError as exc:
            print(f"Ошибка: {exc}")
            return 1

    if args.web is not None:
        from .web import start_background_server

        try:
            server, _ = start_background_server(store, "127.0.0.1", args.web)
            print(f"Веб-интерфейс: http://127.0.0.1:{server.server_address[1]}/")
        except OSError as exc:
            print(f"Не удалось запустить веб-сервер: {exc.strerror or exc}")

    if not batch or args.menu:
        run_menu(store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
