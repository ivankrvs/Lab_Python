"""Общие фикстуры тестов."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lab.models import Student  # noqa: E402
from lab.storage import StudentStore  # noqa: E402

SAMPLE_CSV = """id,name,grade1,grade2,grade3
1,Иванов Иван,78,85,90
2,Иванов Петр,65,70,0
3,Иванова Анна,92,88,95
4,Иванов Олег,100,90,
5,Иванова Юлия,80,,
"""


@pytest.fixture
def sample_students():
    return [
        Student(1, "Иванов Иван", [78, 85, 90]),
        Student(2, "Иванов Петр", [65, 70, 0]),
        Student(3, "Иванова Анна", [92, 88, 95]),
        Student(4, "Иванов Олег", [100, 90, None]),
        Student(5, "Иванова Юлия", [80, None, None]),
    ]


@pytest.fixture
def sample_csv(tmp_path):
    path = tmp_path / "students.csv"
    path.write_text(SAMPLE_CSV, encoding="utf-8", newline="")
    return path


@pytest.fixture
def store(sample_csv):
    result = StudentStore()
    result.load(sample_csv)
    return result
