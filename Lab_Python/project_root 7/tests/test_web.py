import json
import urllib.error
import urllib.request

import pytest

from lab.io_utils import read_students, write_students
from lab.models import Student
from lab.web import start_background_server


@pytest.fixture
def server(store):
    httpd, _ = start_background_server(store, "127.0.0.1", 0)
    yield f"http://127.0.0.1:{httpd.server_address[1]}", store
    httpd.shutdown()
    httpd.server_close()


def call(base, method, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def call_json(base, method, path, payload=None):
    status, body = call(base, method, path, payload)
    return status, json.loads(body.decode("utf-8"))


def test_index_page(server):
    base, _ = server
    status, body = call(base, "GET", "/")
    assert status == 200 and "Студенты и оценки".encode("utf-8") in body


def test_list_students(server):
    base, _ = server
    status, data = call_json(base, "GET", "/api/students")
    assert status == 200
    assert [s["id"] for s in data["students"]] == [1, 2, 3, 4, 5]
    assert data["max_grades"] == 3
    assert data["stats"]["count"] == 5
    assert data["stats"]["best"]["id"] == 4


def test_sort_and_search(server):
    base, _ = server
    _, data = call_json(base, "GET", "/api/students?sort=avg")
    assert [s["id"] for s in data["students"]][:2] == [4, 3]
    _, data = call_json(base, "GET", "/api/students?q=%D0%BE%D0%BB%D0%B5%D0%B3")  # «олег»
    assert [s["id"] for s in data["students"]] == [4]


def test_add_via_web_is_written_to_csv(server, sample_csv):
    base, _ = server
    status, data = call_json(base, "POST", "/api/students", {"name": "Веб Студент", "grades": "90 - 70"})
    assert status == 201 and data["id"] == 6
    saved = {s.id: s for s in read_students(sample_csv)}
    assert saved[6].grades == [90, None, 70]


def test_add_with_array_grades_and_explicit_id(server):
    base, _ = server
    status, data = call_json(base, "POST", "/api/students", {"id": 10, "name": "Аня", "grades": [5, None, 7]})
    assert status == 201 and data["grades"] == [5, None, 7]


def test_update_via_web(server, sample_csv):
    base, _ = server
    status, data = call_json(base, "PUT", "/api/students/1", {"name": "Новое Имя", "grades": "- 99"})
    assert status == 200 and data["grades"] == [None, 99]
    assert next(s for s in read_students(sample_csv) if s.id == 1).name == "Новое Имя"


def test_delete_via_web(server, sample_csv):
    base, _ = server
    status, _ = call_json(base, "DELETE", "/api/students/2")
    assert status == 200
    assert [s.id for s in read_students(sample_csv)] == [1, 3, 4, 5]


def test_terminal_changes_appear_in_web(server, sample_csv):
    """Изменение файла «терминальным» приложением видно через веб-API."""
    base, _ = server
    _, before = call_json(base, "GET", "/api/students")
    write_students(sample_csv, read_students(sample_csv) + [Student(77, "Из терминала", [100])])
    _, after = call_json(base, "GET", "/api/students")
    assert 77 in [s["id"] for s in after["students"]]
    assert after["version"] != before["version"]


def test_errors_are_json_with_proper_status(server):
    base, _ = server
    assert call_json(base, "POST", "/api/students", {"name": "Дубль", "id": 1})[0] == 409
    assert call_json(base, "POST", "/api/students", {"name": "", "grades": ""})[0] == 400
    assert call_json(base, "POST", "/api/students", {"name": "Х", "grades": "abc"})[0] == 400
    assert call_json(base, "POST", "/api/students", {"name": "Х", "grades": "500"})[0] == 400
    assert call_json(base, "PUT", "/api/students/99", {"name": "Х"})[0] == 404
    assert call_json(base, "DELETE", "/api/students/99")[0] == 404
    assert call_json(base, "PUT", "/api/students/1", {})[0] == 400
    assert call_json(base, "GET", "/api/nothing")[0] == 404
    assert call_json(base, "GET", "/api/students?sort=zzz")[0] == 400


def test_bad_json_body(server):
    base, _ = server
    request = urllib.request.Request(base + "/api/students", data=b"{not json", method="POST")
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request, timeout=5)
    assert info.value.code == 400


def test_html_injection_is_data_only(server):
    base, _ = server
    _, data = call_json(base, "POST", "/api/students", {"name": "<script>alert(1)</script>"})
    assert data["name"] == "<script>alert(1)</script>"  # хранится как текст; страница выводит через textContent


def test_export_downloads(server):
    base, _ = server
    status, body = call(base, "GET", "/api/export/students.csv")
    assert status == 200 and body.decode("utf-8").startswith("id,name,grade1,grade2,grade3")
    status, body = call(base, "GET", "/api/export/top.csv?n=2")
    assert body.decode("utf-8").splitlines()[1].startswith("4,Иванов Олег,95.00")
    assert call_json(base, "GET", "/api/export/top.csv?n=abc")[0] == 400
