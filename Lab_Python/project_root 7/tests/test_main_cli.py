from lab import main as cli
from lab.io_utils import read_students
from lab.storage import StudentStore


def feed(monkeypatch, answers):
    """Подменяет input(): отдаёт ответы по очереди, а потом имитирует конец ввода (EOF)."""
    iterator = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(iterator)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", fake_input)


def run(monkeypatch, capsys, csv_path, answers, extra_args=()):
    feed(monkeypatch, answers)
    code = cli.main(["--load", str(csv_path), *extra_args])
    return code, capsys.readouterr().out


def test_exit_immediately(monkeypatch, capsys, sample_csv):
    code, out = run(monkeypatch, capsys, sample_csv, ["0"])
    assert code == 0
    assert "До свидания" in out


def test_show_all_prints_aligned_table(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["3", "0"])
    table_lines = [line for line in out.splitlines() if line.startswith(("|", "+"))]
    assert len(table_lines) == 9  # 3 разделителя + заголовок + 5 строк
    assert len({len(line) for line in table_lines}) == 1  # все строки одной ширины
    assert "Иванова Юлия" in out and "-" in table_lines[-2]  # прочерк в пустых оценках


def test_add_student_saves_to_file(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["4", "", "Петрова Мария", "90 - 70", "0"])
    assert "Студент добавлен" in out
    students = {s.id: s for s in read_students(sample_csv)}
    assert students[6].name == "Петрова Мария"
    assert students[6].grades == [90, None, 70]


def test_add_duplicate_id_shows_error(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["4", "1", "Дубль", "", "0"])
    assert "Ошибка" in out and "уже существует" in out
    assert len(read_students(sample_csv)) == 5


def test_delete_student(monkeypatch, capsys, sample_csv):
    run(monkeypatch, capsys, sample_csv, ["5", "2", "0"])
    assert [s.id for s in read_students(sample_csv)] == [1, 3, 4, 5]


def test_delete_missing_student(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["5", "99", "0"])
    assert "не найден" in out


def test_update_grades_with_empty_marks(monkeypatch, capsys, sample_csv):
    run(monkeypatch, capsys, sample_csv, ["6", "1", "- 50 -  60", "0"])
    student = next(s for s in read_students(sample_csv) if s.id == 1)
    assert student.grades == [None, 50, None, 60]


def test_update_grades_clear_all(monkeypatch, capsys, sample_csv):
    run(monkeypatch, capsys, sample_csv, ["6", "1", "", "0"])
    assert next(s for s in read_students(sample_csv) if s.id == 1).grades == []


def test_update_grades_invalid_input(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["6", "1", "abc", "0"])
    assert "Ошибка" in out
    assert next(s for s in read_students(sample_csv) if s.id == 1).grades == [78, 85, 90]


def test_stats(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["7", "0"])
    assert "Студентов в группе: 5" in out
    assert "Общий средний балл: 77.75" in out
    assert "Лучший студент: Иванов Олег" in out
    assert "Худший студент: Иванов Петр" in out


def test_sort_by_name_and_invalid_key(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["9", "name", "9", "zzz", "0"])
    assert out.index("Иванов Иван") < out.index("Иванов Олег") < out.index("Иванов Петр")
    assert "Неизвестный ключ сортировки" in out


def test_filter(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["10", "анна", "", "", "10", "zzz", "", "", "0"])
    assert "Иванова Анна" in out and "Ничего не найдено." in out


def test_filter_bad_number(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["10", "", "abc", "", "0"])
    assert "должен быть числом" in out


def test_export_top_n(monkeypatch, capsys, sample_csv, tmp_path):
    target = tmp_path / "top2.csv"
    _, out = run(monkeypatch, capsys, sample_csv, ["8", "2", str(target), "0"])
    assert "Экспортировано студентов: 2" in out
    assert target.read_text(encoding="utf-8").splitlines()[1].startswith("4,Иванов Олег,95.00")


def test_export_top_invalid_n(monkeypatch, capsys, sample_csv, tmp_path):
    _, out = run(monkeypatch, capsys, sample_csv, ["8", "abc", "0"])
    assert "целым числом" in out


def test_save_and_load_other_file(monkeypatch, capsys, sample_csv, tmp_path):
    copy = tmp_path / "copy.csv"
    _, out = run(monkeypatch, capsys, sample_csv, ["2", str(copy), "1", str(copy), "0"])
    assert "Сохранено студентов: 5" in out and "Загружено студентов: 5" in out
    assert len(read_students(copy)) == 5


def test_load_missing_file_does_not_crash(monkeypatch, capsys, sample_csv, tmp_path):
    _, out = run(monkeypatch, capsys, sample_csv, ["1", str(tmp_path / "none.csv"), "3", "0"])
    assert "Файл не найден" in out
    assert "Иванов Иван" in out  # прежние данные остались


def test_unknown_menu_item_and_blank(monkeypatch, capsys, sample_csv):
    _, out = run(monkeypatch, capsys, sample_csv, ["abc", "", "99", "0"])
    assert out.count("Неизвестный пункт меню") == 3


def test_eof_ends_gracefully(monkeypatch, capsys, sample_csv):
    code, out = run(monkeypatch, capsys, sample_csv, ["4"])  # ввод оборвался внутри действия
    assert code == 0 and "Ввод завершён" in out


def test_extended_stats_and_export_json(monkeypatch, capsys, sample_csv, tmp_path):
    target = tmp_path / "s.json"
    _, out = run(monkeypatch, capsys, sample_csv, ["11", "12", "json", str(target), "12", "xml", "0"])
    assert "Медиана: 86.5" in out
    assert target.exists()
    assert "Неизвестный формат" in out


def test_missing_default_file_starts_empty(monkeypatch, capsys, tmp_path):
    path = tmp_path / "new.csv"
    _, out = run(monkeypatch, capsys, path, ["4", "", "Аня", "5", "0"])
    assert "начат пустой список" in out
    assert [s.name for s in read_students(path)] == ["Аня"]


def test_broken_file_is_not_overwritten(monkeypatch, capsys, tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("id,name,grade1\n1,Аня,xxx\n", encoding="utf-8")
    _, out = run(monkeypatch, capsys, path, ["4", "", "Боря", "5", "0"])
    assert "Ошибка" in out and "grade1" in out
    assert path.read_text(encoding="utf-8") == "id,name,grade1\n1,Аня,xxx\n"


def test_picks_up_changes_made_by_another_app(monkeypatch, capsys, sample_csv):
    """Имитация второго приложения: между командами меню файл меняется снаружи."""
    other = StudentStore(sample_csv)
    other.load()
    answers = iter(["3", "3", "0"])
    calls = {"n": 0}

    def fake_input(prompt=""):
        calls["n"] += 1
        if calls["n"] == 2:  # после первого показа таблицы «веб» добавляет студента
            from lab.models import Student
            from lab.processing import add_student

            other.update(lambda cur: add_student(cur, Student(50, "Веб Студент", [88])))
        return next(answers)

    monkeypatch.setattr("builtins.input", fake_input)
    cli.main(["--load", str(sample_csv)])
    out = capsys.readouterr().out
    assert "файл изменён другим приложением" in out
    assert "Веб Студент" in out


def test_batch_top_and_save(monkeypatch, capsys, sample_csv, tmp_path):
    feed(monkeypatch, [])
    top, copy = tmp_path / "t.csv", tmp_path / "c.csv"
    code = cli.main(["--load", str(sample_csv), "--top", "3", "--top-out", str(top), "--save", str(copy)])
    out = capsys.readouterr().out
    assert code == 0 and "ТОП-3" in out
    assert len(top.read_text(encoding="utf-8").splitlines()) == 4
    assert len(read_students(copy)) == 5
    assert "Выберите пункт" not in out  # меню не открывалось


def test_batch_errors_return_code_1(monkeypatch, capsys, sample_csv, tmp_path):
    code = cli.main(["--load", str(tmp_path), "--top", "3"])
    assert code == 1
    code = cli.main(["--load", str(sample_csv), "--top", "0", "--top-out", str(tmp_path / "t.csv")])
    assert code == 1
    assert "Ошибка" in capsys.readouterr().out


def test_no_autosave_flag(monkeypatch, capsys, sample_csv):
    original = sample_csv.read_text(encoding="utf-8")
    run(monkeypatch, capsys, sample_csv, ["5", "1", "0"], extra_args=["--no-autosave"])
    assert sample_csv.read_text(encoding="utf-8") == original
