"""Хранилище студентов поверх CSV-файла с синхронизацией между процессами.

CSV-файл - единый источник истины. Каждое изменение сразу записывается в файл
(атомарно), а перед каждым действием хранилище проверяет, не изменился ли файл
(время изменения + размер) и при необходимости перечитывает его. Так консольное
приложение и веб-сервер, запущенные отдельно, видят изменения друг друга.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from .errors import StorageError
from .io_utils import PathLike, read_students, write_students
from .models import Student

Signature = Optional[Tuple[int, int]]


def file_signature(path: Path) -> Signature:
    """Отпечаток файла (mtime_ns, size) или ``None``, если файла нет."""
    try:
        info = path.stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


class StudentStore:
    """Потокобезопасный список студентов, привязанный к CSV-файлу."""

    def __init__(self, path: Optional[PathLike] = None, autosave: bool = True) -> None:
        self._lock = threading.RLock()
        self._path: Optional[Path] = Path(path) if path else None
        self._students: List[Student] = []
        self._signature: Signature = None
        self._autosave = autosave
        self.last_error: Optional[str] = None

    @property
    def path(self) -> Optional[Path]:
        """Рабочий файл (``None``, если не задан)."""
        return self._path

    @property
    def students(self) -> List[Student]:
        """Копия текущего списка студентов."""
        with self._lock:
            return list(self._students)

    @property
    def version(self) -> str:
        """Строка-версия данных на диске; меняется при каждом изменении файла."""
        sig = self._signature
        return "none" if sig is None else f"{sig[0]}-{sig[1]}"

    def load(self, path: Optional[PathLike] = None, missing_ok: bool = False) -> List[Student]:
        """Загружает студентов и делает файл рабочим.

        При ошибке состояние хранилища не меняется.
        """
        with self._lock:
            target = Path(path) if path else self._path
            if target is None:
                raise StorageError("Не задан файл для загрузки")
            if missing_ok and not target.exists():
                students: List[Student] = []
            else:
                students = read_students(target)
            self._students = students
            self._path = target
            self._signature = file_signature(target)
            self.last_error = None
            return list(students)

    def refresh_if_changed(self) -> bool:
        """Перечитывает файл, если его изменили снаружи. Возвращает ``True``, если данные обновились.

        Если файл изменён некорректно, данные в памяти сохраняются, а причина
        записывается в ``last_error`` (повторно одна и та же версия не разбирается).
        """
        with self._lock:
            if self._path is None:
                return False
            sig = file_signature(self._path)
            if sig == self._signature:
                return False
            if sig is None:
                self._signature = None
                return False
            try:
                self._students = read_students(self._path)
            except StorageError as exc:
                self._signature = sig
                self.last_error = str(exc)
                return False
            except Exception as exc:  # DuplicateIdError и прочие ошибки данных
                self._signature = sig
                self.last_error = str(exc)
                return False
            self._signature = sig
            self.last_error = None
            return True

    def update(self, change: Callable[[List[Student]], Sequence[Student]]) -> List[Student]:
        """Применяет чистую функцию к списку, затем (при автосохранении) пишет файл.

        Операция транзакционная: при ошибке в ``change`` или при записи прежний
        список остаётся без изменений.
        """
        with self._lock:
            self.refresh_if_changed()
            new_students = list(change(list(self._students)))
            old_students = self._students
            self._students = new_students
            if self._autosave and self._path is not None:
                try:
                    self._write(self._path)
                except StorageError:
                    self._students = old_students
                    raise
            return list(new_students)

    def save(self, path: Optional[PathLike] = None) -> Path:
        """Сохраняет в ``path`` (копия) либо в рабочий файл, если путь не указан."""
        with self._lock:
            target = Path(path) if path else self._path
            if target is None:
                raise StorageError("Не задан файл для сохранения: укажите путь")
            self._write(target)
            return target

    def _write(self, target: Path) -> None:
        write_students(target, self._students)
        if self._path is not None and _same_file(target, self._path):
            self._signature = file_signature(self._path)
            self.last_error = None


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


def open_store(path: PathLike, autosave: bool = True) -> StudentStore:
    """Создаёт хранилище и загружает файл (если файла нет - пустой список)."""
    store = StudentStore(autosave=autosave)
    store.load(path, missing_ok=True)
    return store
