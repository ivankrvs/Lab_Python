"""Локальный веб-сервер (только стандартная библиотека). Запуск: ``python -m lab.web``.

REST API:
    GET    /api/students?sort=avg|name|id&q=текст   список + статистика
    POST   /api/students                            добавить {id?, name, grades}
    PUT    /api/students/<id>                       изменить {name?, grades?}
    DELETE /api/students/<id>                       удалить
    GET    /api/export/students.csv                 скачать CSV
    GET    /api/export/top.csv?n=3                  скачать ТОП-N
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from .errors import (
    DuplicateIdError,
    StorageError,
    StudentAppError,
    StudentNotFoundError,
    ValidationError,
)
from .io_utils import dump_students, dump_top
from .models import Student, normalize_grades, parse_grades_line, parse_student_id
from .processing import (
    add_student,
    find_student,
    group_stats,
    next_free_id,
    remove_student,
    sort_students,
    update_grades,
    update_name,
)
from .storage import StudentStore, open_store

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 1_000_000
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
_STUDENT_PATH = re.compile(r"^/api/students/(\d+)$")


def grades_from_payload(value: Any) -> List[Optional[int]]:
    """Оценки из JSON: строка (``"90 - 75"``), массив или ``null``."""
    if value is None:
        return []
    if isinstance(value, str):
        return parse_grades_line(value)
    if isinstance(value, list):
        return normalize_grades(value)
    raise ValidationError("Поле grades должно быть строкой или массивом")


def _person(student: Optional[Student]) -> Optional[Dict[str, Any]]:
    return None if student is None else {"id": student.id, "name": student.name, "average": round(student.average, 2)}


def build_snapshot(store: StudentStore, sort: str = "id", query: str = "") -> Dict[str, Any]:
    """Данные для веб-страницы: студенты, статистика, версия файла."""
    store.refresh_if_changed()
    students = store.students
    stats = group_stats(students)
    shown = students
    query = query.strip()
    if query:
        shown = [s for s in students if query.casefold() in s.name.casefold() or query == str(s.id)]
    shown = sort_students(shown, sort)
    return {
        "students": [s.to_dict() for s in shown],
        "max_grades": max((len(s.grades) for s in students), default=0),
        "stats": {
            "count": stats.count,
            "overall_avg": round(stats.overall_avg, 2),
            "best": _person(stats.best),
            "worst": _person(stats.worst),
        },
        "version": store.version,
        "file": str(store.path) if store.path else None,
        "error": store.last_error,
        "next_id": next_free_id(students),
    }


class StudentRequestHandler(BaseHTTPRequestHandler):
    """Обработчик HTTP-запросов; состояние берётся из ``self.server.store``."""

    server_version = "StudentsLab/1.0"

    @property
    def store(self) -> StudentStore:
        return self.server.store  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - тихий режим
        pass

    # --- низкоуровневые помощники -------------------------------------------------
    def _send(self, status: int, body: bytes, content_type: str, headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _read_json(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise ValidationError("Некорректный заголовок Content-Length") from None
        if length > MAX_BODY_BYTES:
            raise ValidationError("Слишком большое тело запроса")
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            raise ValidationError("Тело запроса должно быть корректным JSON") from None
        if not isinstance(payload, dict):
            raise ValidationError("Ожидался JSON-объект")
        return payload

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            self._route(method, parsed.path, query)
        except ValidationError as exc:
            self._send_json(400, {"error": str(exc)})
        except StudentNotFoundError as exc:
            self._send_json(404, {"error": str(exc)})
        except DuplicateIdError as exc:
            self._send_json(409, {"error": str(exc)})
        except StorageError as exc:
            self._send_json(500, {"error": str(exc)})
        except StudentAppError as exc:
            self._send_json(400, {"error": str(exc)})
        except Exception as exc:  # сервер не должен падать от одного запроса
            self._send_json(500, {"error": f"Внутренняя ошибка: {type(exc).__name__}"})

    # --- маршруты -----------------------------------------------------------------
    def _route(self, method: str, path: str, query: Dict[str, List[str]]) -> None:
        if method == "GET" and path in ("/", "/index.html"):
            page = (STATIC_DIR / "index.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
        elif method == "GET" and path == "/api/students":
            sort = query.get("sort", ["id"])[0]
            self._send_json(200, build_snapshot(self.store, sort, query.get("q", [""])[0]))
        elif method == "POST" and path == "/api/students":
            self._create()
        elif method == "GET" and path == "/api/export/students.csv":
            self._download_csv(lambda handle: dump_students(handle, self.store.students), "students.csv")
        elif method == "GET" and path == "/api/export/top.csv":
            raw_n = query.get("n", ["3"])[0]
            try:
                n = int(raw_n)
            except ValueError:
                raise ValidationError(f"N должно быть целым числом, получено: '{raw_n}'") from None
            self._download_csv(lambda handle: dump_top(handle, self.store.students, n), f"top{n}.csv")
        else:
            match = _STUDENT_PATH.match(path)
            if match and method == "PUT":
                self._update(int(match.group(1)))
            elif match and method == "DELETE":
                student_id = int(match.group(1))
                self.store.update(lambda current: remove_student(current, student_id))
                self._send_json(200, {"deleted": student_id})
            else:
                self._send_json(404, {"error": f"Не найдено: {method} {path}"})

    def _create(self) -> None:
        payload = self._read_json()
        raw_id = payload.get("id")
        if raw_id in (None, ""):
            raw_id = next_free_id(self.store.students)
        student = Student(parse_student_id(raw_id), payload.get("name", ""), grades_from_payload(payload.get("grades")))
        self.store.update(lambda current: add_student(current, student))
        self._send_json(201, student.to_dict())

    def _update(self, student_id: int) -> None:
        payload = self._read_json()
        if "name" not in payload and "grades" not in payload:
            raise ValidationError("Укажите name и/или grades")
        grades = grades_from_payload(payload["grades"]) if "grades" in payload else None

        def change(current: List[Student]) -> List[Student]:
            result = current
            if "name" in payload:
                result = update_name(result, student_id, payload["name"])
            if grades is not None:
                result = update_grades(result, student_id, grades)
            find_student(result, student_id)
            return result

        updated = self.store.update(change)
        self._send_json(200, find_student(updated, student_id).to_dict())

    def _download_csv(self, writer: Any, filename: str) -> None:
        buffer = io.StringIO()
        writer(buffer)
        self._send(
            200,
            buffer.getvalue().encode("utf-8"),
            "text/csv; charset=utf-8",
            {"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")


def create_server(store: StudentStore, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """Создаёт HTTP-сервер (порт 0 - выбрать свободный)."""
    server = ThreadingHTTPServer((host, port), StudentRequestHandler)
    server.daemon_threads = True
    server.store = store  # type: ignore[attr-defined]
    return server


def start_background_server(
    store: StudentStore, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT
) -> Tuple[ThreadingHTTPServer, threading.Thread]:
    """Запускает сервер в фоновом потоке (для тестов и ``lab.main --web``)."""
    server = create_server(store, host, port)
    thread = threading.Thread(target=server.serve_forever, name="students-web", daemon=True)
    thread.start()
    return server, thread


def main(argv: Optional[List[str]] = None) -> int:
    """Запуск отдельного веб-сервера: ``python -m lab.web --load data/students.csv``."""
    from .main import DEFAULT_CSV, _configure_console

    _configure_console()
    parser = argparse.ArgumentParser(prog="python -m lab.web", description="Веб-интерфейс списка студентов")
    parser.add_argument(
        "--load", "-l", default=DEFAULT_CSV, metavar="CSV", help=f"рабочий CSV-файл (по умолчанию {DEFAULT_CSV})"
    )
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    try:
        store = open_store(args.load)
    except StudentAppError as exc:
        print(f"Ошибка: {exc}")
        return 1
    try:
        server = create_server(store, args.host, args.port)
    except OSError as exc:
        print(f"Не удалось запустить сервер на {args.host}:{args.port}: {exc.strerror or exc}")
        return 1
    print(f"Файл: {args.load}")
    print(f"Веб-интерфейс: http://{args.host}:{server.server_address[1]}/  (Ctrl+C - остановка)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
