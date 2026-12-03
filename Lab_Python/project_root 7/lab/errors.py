"""Собственная иерархия исключений приложения.

StudentAppError
├── ValidationError        - некорректные данные (ввод пользователя, ячейки CSV, JSON)
├── DuplicateIdError       - студент с таким id уже существует
├── StudentNotFoundError   - студент с таким id не найден
└── StorageError           - проблемы с хранилищем
    ├── FileAccessError    - файл не найден / нет прав / ошибка ОС
    └── CsvFormatError     - файл прочитан, но формат неверный
"""

from __future__ import annotations


class StudentAppError(Exception):
    """Базовое исключение приложения: его перехватывают CLI и веб-сервер."""


class ValidationError(StudentAppError):
    """Данные не прошли проверку (тип, диапазон, пустое значение и т. п.)."""


class DuplicateIdError(StudentAppError):
    """Нарушена уникальность id студента."""


class StudentNotFoundError(StudentAppError):
    """Студент с запрошенным id отсутствует в списке."""


class StorageError(StudentAppError):
    """Базовая ошибка работы с файлами."""


class FileAccessError(StorageError):
    """Файл недоступен: не найден, нет прав, это каталог и т. д."""


class CsvFormatError(StorageError):
    """Содержимое файла не соответствует ожидаемому формату CSV."""
