import io

import pytest

from lab import io_utils
from lab.errors import CsvFormatError, DuplicateIdError, FileAccessError
from lab.io_utils import (
    dump_students,
    export_json,
    export_markdown,
    export_top_csv,
    parse_rows,
    read_students,
    write_students,
)
from lab.models import Student


def write(path, text):
    path.write_text(text, encoding="utf-8", newline="")
    return path


def test_read_with_header(sample_csv):
    students = read_students(sample_csv)
    assert [s.id for s in students] == [1, 2, 3, 4, 5]
    assert students[0].name == "Иванов Иван"
    assert students[0].grades == [78, 85, 90]


def test_read_empty_cells_become_missing(sample_csv):
    students = read_students(sample_csv)
    assert students[3].grades == [100, 90]  # хвостовой пропуск отброшен
    assert students[4].grades == [80]


def test_read_inner_empty_cell_kept(tmp_path):
    path = write(tmp_path / "a.csv", "id,name,grade1,grade2,grade3\n1,Аня,10,,30\n")
    assert read_students(path)[0].grades == [10, None, 30]


def test_read_without_header(tmp_path):
    path = write(tmp_path / "a.csv", "1,Иванов Иван,78,85\n2,Петров,,\n")
    students = read_students(path)
    assert [s.id for s in students] == [1, 2]
    assert students[1].grades == []


def test_read_header_case_and_bom(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes("\ufeffID,Name,grade1\r\n1,Аня,5\r\n".encode("utf-8"))
    assert read_students(path)[0].name == "Аня"


def test_read_skips_blank_lines(tmp_path):
    path = write(tmp_path / "a.csv", "id,name\n\n1,Аня\n,,\n\n2,Боря\n")
    assert [s.id for s in read_students(path)] == [1, 2]


def test_read_quoted_name_with_comma(tmp_path):
    path = write(tmp_path / "a.csv", 'id,name,grade1\n1,"Иванов, Иван",50\n')
    assert read_students(path)[0].name == "Иванов, Иван"


def test_read_only_header(tmp_path):
    assert read_students(write(tmp_path / "a.csv", "id,name\n")) == []


def test_read_empty_file(tmp_path):
    assert read_students(write(tmp_path / "a.csv", "")) == []


def test_missing_file(tmp_path):
    with pytest.raises(FileAccessError, match="не найден"):
        read_students(tmp_path / "nope.csv")


def test_directory_instead_of_file(tmp_path):
    with pytest.raises(FileAccessError):
        read_students(tmp_path)


def test_permission_denied(sample_csv, monkeypatch):
    def deny(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(io_utils.Path, "open", deny)
    with pytest.raises(FileAccessError, match="прав"):
        read_students(sample_csv)


def test_wrong_encoding(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes("id,name\n1,Иванов\n".encode("cp1251"))
    with pytest.raises(CsvFormatError, match="UTF-8"):
        read_students(path)


@pytest.mark.parametrize(
    "text, fragment",
    [
        ("id,name,grade1\n1,Аня,abc\n", "grade1"),
        ("id,name,grade1\n1,Аня,101\n", "диапазона"),
        ("id,name,grade1\nx,Аня,5\n", "ID"),
        ("id,name,grade1\n1,,5\n", "пустым"),
        ("id,name,grade1\n7\n", "минимум 2 колонки"),
        ("id,title\n1,Аня\n", "заголовок"),
        ("1,Аня,5.5\n", "целым числом"),
    ],
)
def test_invalid_rows(tmp_path, text, fragment):
    with pytest.raises(CsvFormatError, match=fragment):
        read_students(write(tmp_path / "a.csv", text))


def test_error_reports_line_numbers(tmp_path):
    path = write(tmp_path / "a.csv", "id,name,grade1\n1,Аня,5\n2,Боря,zzz\n")
    with pytest.raises(CsvFormatError, match="строка 3"):
        read_students(path)


def test_many_errors_are_collected_and_truncated(tmp_path):
    rows = "".join(f"{i},Имя{i},bad\n" for i in range(1, 11))
    with pytest.raises(CsvFormatError, match="и ещё 5"):
        read_students(write(tmp_path / "a.csv", "id,name,grade1\n" + rows))


def test_duplicate_ids(tmp_path):
    path = write(tmp_path / "a.csv", "id,name\n1,Аня\n1,Боря\n")
    with pytest.raises(DuplicateIdError, match="id=1"):
        read_students(path)


def test_parse_rows_pure_function():
    students = parse_rows([(1, ["1", "Аня", "5"]), (2, []), (3, ["2", "Боря"])])
    assert [s.id for s in students] == [1, 2]


def test_write_with_header_and_alignment(tmp_path):
    path = tmp_path / "out.csv"
    write_students(path, [Student(1, "Аня", [1, 2, 3]), Student(2, "Боря", [5]), Student(3, "Вера", [])])
    assert path.read_text(encoding="utf-8").splitlines() == [
        "id,name,grade1,grade2,grade3",
        "1,Аня,1,2,3",
        "2,Боря,5,,",
        "3,Вера,,,",
    ]


def test_write_without_header(tmp_path):
    path = tmp_path / "out.csv"
    write_students(path, [Student(1, "Аня", [4])], header=False)
    assert path.read_text(encoding="utf-8") == "1,Аня,4\n"


def test_write_empty_list(tmp_path):
    path = tmp_path / "out.csv"
    write_students(path, [])
    assert path.read_text(encoding="utf-8") == "id,name\n"


def test_roundtrip(tmp_path, sample_students):
    path = tmp_path / "out.csv"
    write_students(path, sample_students)
    assert read_students(path) == sample_students


def test_roundtrip_without_header(tmp_path, sample_students):
    path = tmp_path / "out.csv"
    write_students(path, sample_students, header=False)
    assert read_students(path) == sample_students


def test_roundtrip_name_with_comma_and_quotes(tmp_path):
    students = [Student(1, 'Иванов, "Иван"', [5, None, 7])]
    path = tmp_path / "out.csv"
    write_students(path, students)
    assert read_students(path) == students


def test_write_creates_parent_dirs_and_no_temp_left(tmp_path):
    path = tmp_path / "nested" / "dir" / "out.csv"
    write_students(path, [Student(1, "Аня")])
    assert path.exists()
    assert [p.name for p in path.parent.iterdir()] == ["out.csv"]


def test_write_to_directory_fails_cleanly(tmp_path):
    with pytest.raises(FileAccessError):
        write_students(tmp_path, [Student(1, "Аня")])


def test_write_permission_denied(tmp_path, monkeypatch):
    def deny(*args, **kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(io_utils.tempfile, "mkstemp", deny)
    with pytest.raises(FileAccessError, match="прав"):
        write_students(tmp_path / "x.csv", [Student(1, "Аня")])


def test_dump_students_to_stream(sample_students):
    buffer = io.StringIO()
    dump_students(buffer, sample_students)
    assert buffer.getvalue().startswith("id,name,grade1,grade2,grade3\n1,Иванов Иван,78,85,90\n")


def test_export_top(tmp_path, sample_students):
    path = tmp_path / "top.csv"
    assert export_top_csv(path, sample_students, 2) == 2
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "id,name,average,grades"
    assert lines[1] == "4,Иванов Олег,95.00,100 90"
    assert lines[2] == "3,Иванова Анна,91.67,92 88 95"


def test_export_top_invalid_n(tmp_path, sample_students):
    from lab.errors import ValidationError

    with pytest.raises(ValidationError):
        export_top_csv(tmp_path / "t.csv", sample_students, 0)
    assert not (tmp_path / "t.csv").exists()


def test_export_json_and_markdown(tmp_path, sample_students):
    export_json(tmp_path / "s.json", sample_students)
    export_markdown(tmp_path / "s.md", sample_students)
    assert '"name": "Иванов Иван"' in (tmp_path / "s.json").read_text(encoding="utf-8")
    markdown = (tmp_path / "s.md").read_text(encoding="utf-8")
    assert markdown.startswith("| id | ФИО | grade1 | grade2 | grade3 | average |")
    assert "| 1 | Иванов Иван | 78 | 85 | 90 | 84.33 |" in markdown
