import os

import pytest

from lab.errors import FileAccessError, StorageError
from lab.io_utils import write_students
from lab.models import Student
from lab.processing import add_student, remove_student
from lab.storage import StudentStore, open_store


def bump_mtime(path):
    """Гарантирует, что mtime изменился (на файловых системах с грубым разрешением)."""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))


def test_load_and_update_autosaves(store, sample_csv):
    store.update(lambda cur: add_student(cur, Student(9, "Новый", [10])))
    assert "9,Новый,10" in sample_csv.read_text(encoding="utf-8")


def test_update_is_transactional_on_logic_error(store):
    before = store.students
    with pytest.raises(Exception):
        store.update(lambda cur: remove_student(cur, 999))
    assert store.students == before


def test_update_rolls_back_when_write_fails(store, monkeypatch):
    from lab import storage

    def fail(*args, **kwargs):
        raise FileAccessError("disk full")

    before = store.students
    monkeypatch.setattr(storage, "write_students", fail)
    with pytest.raises(FileAccessError):
        store.update(lambda cur: add_student(cur, Student(9, "Новый")))
    assert store.students == before


def test_no_autosave(sample_csv):
    store = StudentStore(sample_csv, autosave=False)
    store.load()
    original = sample_csv.read_text(encoding="utf-8")
    store.update(lambda cur: add_student(cur, Student(9, "Новый")))
    assert sample_csv.read_text(encoding="utf-8") == original
    assert len(store.students) == 6


def test_external_change_is_picked_up(store, sample_csv):
    other = StudentStore(sample_csv)
    other.load()
    other.update(lambda cur: add_student(cur, Student(10, "Из другого процесса", [77])))
    assert store.refresh_if_changed() is True
    assert any(s.id == 10 for s in store.students)
    assert store.refresh_if_changed() is False


def test_own_write_does_not_trigger_refresh(store):
    store.update(lambda cur: add_student(cur, Student(11, "Я")))
    assert store.refresh_if_changed() is False


def test_update_merges_with_external_change(store, sample_csv):
    write_students(sample_csv, store.students + [Student(20, "Внешний")])
    bump_mtime(sample_csv)
    store.update(lambda cur: add_student(cur, Student(21, "Локальный")))
    ids = [s.id for s in store.students]
    assert 20 in ids and 21 in ids


def test_corrupted_external_file_keeps_memory_and_reports(store, sample_csv):
    sample_csv.write_text("id,name,grade1\n1,Аня,xxx\n", encoding="utf-8")
    bump_mtime(sample_csv)
    assert store.refresh_if_changed() is False
    assert store.last_error and "grade1" in store.last_error
    assert len(store.students) == 5


def test_version_changes_with_file(store, sample_csv):
    before = store.version
    write_students(sample_csv, [Student(1, "Только один")])
    bump_mtime(sample_csv)
    store.refresh_if_changed()
    assert store.version != before


def test_deleted_file_is_recreated_on_save(store, sample_csv):
    sample_csv.unlink()
    assert store.refresh_if_changed() is False
    store.update(lambda cur: cur)
    assert sample_csv.exists()


def test_open_store_missing_file(tmp_path):
    store = open_store(tmp_path / "new.csv")
    assert store.students == []
    store.update(lambda cur: add_student(cur, Student(1, "Аня")))
    assert (tmp_path / "new.csv").exists()


def test_load_failure_keeps_state(store, tmp_path):
    before = store.students
    with pytest.raises(FileAccessError):
        store.load(tmp_path / "missing.csv")
    assert store.students == before


def test_save_without_path():
    with pytest.raises(StorageError):
        StudentStore().save()


def test_save_copy_does_not_switch_working_file(store, sample_csv, tmp_path):
    copy = tmp_path / "copy.csv"
    store.save(copy)
    assert copy.exists() and store.path == sample_csv
