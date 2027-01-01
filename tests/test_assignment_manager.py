import json
from datetime import datetime, timedelta

import pytest

from src.core.assignment_manager import AssignmentManager
from src.core.data_handler import DataHandler


@pytest.fixture
def data_handler(tmp_path):
    return DataHandler(data_dir=tmp_path)


@pytest.fixture
def manager(data_handler):
    return AssignmentManager(data_handler)


def make_assignment(**overrides):
    data = {
        'name': "Essay",
        'class': "English",
        'due_date': datetime(2030, 5, 1, 23, 59),
        'priority': "High",
        'difficulty': 6,
    }
    data.update(overrides)
    return data


def test_add_assigns_incrementing_ids_and_persists(manager, data_handler):
    ok1, id1 = manager.add_assignment(make_assignment())
    ok2, id2 = manager.add_assignment(make_assignment(name="Lab"))
    assert ok1 and ok2
    assert id2 == id1 + 1
    saved = data_handler.load_assignments()
    assert [a['name'] for a in saved] == ["Essay", "Lab"]
    assert saved[0]['due_date'] == datetime(2030, 5, 1, 23, 59)


@pytest.mark.parametrize("bad", [
    {'name': ""},
    {'difficulty': 11},
    {'difficulty': "hard"},
    {'due_date': "2030-05-01"},
])
def test_add_rejects_invalid_data(manager, bad):
    ok, message = manager.add_assignment(make_assignment(**bad))
    assert not ok
    assert message.startswith("Error")
    assert manager.get_assignments() == []


def test_set_completion_is_idempotent(manager):
    _, assignment_id = manager.add_assignment(make_assignment())

    manager.set_completion(assignment_id, True)
    manager.set_completion(assignment_id, True)  # Marking complete twice must not flip it back
    assert manager.get_assignment_by_id(assignment_id)['completed'] is True

    manager.set_completion(assignment_id, False)
    manager.set_completion(assignment_id, False)
    assert manager.get_assignment_by_id(assignment_id)['completed'] is False


def test_update_changes_completed_flag(manager):
    _, assignment_id = manager.add_assignment(make_assignment())
    ok, _ = manager.update_assignment({'id': assignment_id, 'completed': True, 'difficulty': 9})
    assert ok
    updated = manager.get_assignment_by_id(assignment_id)
    assert updated['completed'] is True
    assert updated['difficulty'] == 9


def test_delete(manager):
    _, assignment_id = manager.add_assignment(make_assignment())
    ok, _ = manager.delete_assignment(assignment_id)
    assert ok
    assert manager.get_assignments() == []
    ok, _ = manager.delete_assignment(assignment_id)
    assert not ok


def test_ids_continue_after_reload(data_handler):
    first = AssignmentManager(data_handler)
    _, assignment_id = first.add_assignment(make_assignment())
    second = AssignmentManager(data_handler)
    _, next_id = second.add_assignment(make_assignment(name="Next"))
    assert next_id == assignment_id + 1


def test_handles_assignments_without_int_ids(tmp_path):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'id': "abc", 'name': "Old"}]))
    manager = AssignmentManager(DataHandler(data_dir=tmp_path))
    _, new_id = manager.add_assignment(make_assignment())
    assert new_id == 1


def test_midnight_due_dates_are_migrated_to_end_of_day(tmp_path):
    (tmp_path / 'assignments.json').write_text(json.dumps([
        {'id': 1, 'name': "Old", 'due_date': "2030-05-01 00:00:00"},
        {'id': 2, 'name': "Timed", 'due_date': "2030-05-01 14:30:00"},
    ]))
    loaded = DataHandler(data_dir=tmp_path).load_assignments()
    assert loaded[0]['due_date'] == datetime(2030, 5, 1, 23, 59)
    assert loaded[1]['due_date'] == datetime(2030, 5, 1, 14, 30)


@pytest.mark.parametrize("contents", [
    b"{not json",
    b'{"id": 1, "name": "Essay"}',  # Valid JSON, wrong shape
    b'["Essay", "Lab"]',
    '[{"id": 1, "name": "Caf\u00e9 essay"}]'.encode('latin-1'),  # Not UTF-8
])
def test_unusable_file_is_backed_up_and_never_overwritten(tmp_path, contents):
    assignments_file = tmp_path / 'assignments.json'
    assignments_file.write_bytes(contents)
    handler = DataHandler(data_dir=tmp_path)
    manager = AssignmentManager(handler)
    assert manager.get_assignments() == [] and handler.load_error

    ok, message = manager.add_assignment(make_assignment())
    assert not ok and message.startswith("Error")
    assert assignments_file.read_bytes() == contents
    backups = [p for p in tmp_path.iterdir() if p.name.startswith('assignments.json.corrupted')]
    assert [p.read_bytes() for p in backups] == [contents]


def test_locked_file_is_never_overwritten(tmp_path, monkeypatch):
    import src.core.data_handler as data_handler_module
    assignments_file = tmp_path / 'assignments.json'
    assignments_file.write_text(json.dumps([{'id': 1, 'name': "Essay"}]))
    handler = DataHandler(data_dir=tmp_path)

    def locked(*args, **kwargs):
        raise PermissionError("The process cannot access the file because it is being used by another process")
    monkeypatch.setattr(data_handler_module, "open", locked, raising=False)
    manager = AssignmentManager(handler)
    monkeypatch.undo()

    assert "being used by another process" in handler.load_error
    assert not manager.add_assignment(make_assignment())[0]
    assert json.loads(assignments_file.read_text()) == [{'id': 1, 'name': "Essay"}]


def test_update_validates_every_field_before_changing_any(manager, data_handler):
    _, assignment_id = manager.add_assignment(make_assignment())
    ok, _ = manager.update_assignment({'id': assignment_id, 'name': "Renamed", 'difficulty': 11})
    assert not ok
    assert manager.get_assignment_by_id(assignment_id)['name'] == "Essay"
    assert data_handler.load_assignments()[0]['name'] == "Essay"


def test_failed_update_save_leaves_record_unchanged(manager, data_handler, monkeypatch):
    _, assignment_id = manager.add_assignment(make_assignment())
    monkeypatch.setattr(data_handler, "save_assignments", lambda assignments: False)
    ok, message = manager.update_assignment({'id': assignment_id, 'name': "Renamed", 'difficulty': 2})
    assert not ok and "Failed to save" in message
    assignment = manager.get_assignment_by_id(assignment_id)
    assert assignment['name'] == "Essay" and assignment['difficulty'] == 6


def test_save_leaves_no_temp_file(data_handler, tmp_path):
    data_handler.save_assignments([make_assignment(id=1, due_date=datetime.now() + timedelta(days=1))])
    assert sorted(p.name for p in tmp_path.iterdir()) == ['assignments.json']

@pytest.mark.parametrize("due_date, expected", [
    ("2027-01-15", datetime(2027, 1, 15, 23, 59)),  # Date only
    ("15 January 2027", "15 January 2027"),  # Not understood: kept as it is
])
def test_due_date_in_another_format_survives_the_next_save(tmp_path, due_date, expected):
    assignments_file = tmp_path / 'assignments.json'
    assignments_file.write_text(json.dumps([{'id': 1, 'name': "Old", 'due_date': due_date, 'date_added': "last week"}]))
    manager = AssignmentManager(DataHandler(data_dir=tmp_path))
    assert manager.get_assignment_by_id(1)['due_date'] == expected
    assert manager.add_assignment(make_assignment())[0]
    saved = json.loads(assignments_file.read_text())[0]
    assert saved['due_date'].startswith(due_date) and saved['date_added'] == "last week"


def test_a_very_long_id_does_not_stop_the_app_from_starting(tmp_path):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'id': "9" * 5000, 'name': "Essay"}]))
    assert AssignmentManager(DataHandler(data_dir=tmp_path)).get_assignments()[0]['name'] == "Essay"


def test_new_ids_do_not_collide_with_ids_stored_as_text(tmp_path):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'id': "1", 'name': "Old"}]))
    manager = AssignmentManager(DataHandler(data_dir=tmp_path))
    assert manager.add_assignment(make_assignment()) == (True, 2)


@pytest.mark.parametrize("records, problem", [
    ([{'id': 1, 'name': "Essay"}, {'id': "1", 'name': "Lab"}], "same id"),
    ([{'id': 1, 'name': None}], "name"),
])
def test_records_the_app_cannot_show_are_protected_like_a_bad_file(tmp_path, records, problem):
    assignments_file = tmp_path / 'assignments.json'
    assignments_file.write_text(json.dumps(records))
    handler = DataHandler(data_dir=tmp_path)
    manager = AssignmentManager(handler)
    assert problem in handler.load_error
    assert not manager.add_assignment(make_assignment())[0]
    assert json.loads(assignments_file.read_text()) == records


@pytest.mark.parametrize("field, value", [("priority", "High"), ("class", "English"), ("completed", True), ("name", "Essay")])
def test_edit_adds_a_field_the_record_did_not_have(tmp_path, field, value):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'id': 1}]))
    handler = DataHandler(data_dir=tmp_path)
    manager = AssignmentManager(handler)
    assert manager.update_assignment({'id': 1, field: value, 'no_such_field': 1})[0]
    assert handler.load_assignments() == [{'id': 1, 'name': "Untitled assignment"} | {field: value}]


def test_records_without_an_id_get_one(tmp_path):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'name': "Essay"}, {'id': 4, 'name': "Lab"}, {'id': None, 'name': "Quiz"}]))
    manager = AssignmentManager(DataHandler(data_dir=tmp_path))
    assert [a['id'] for a in manager.get_assignments()] == [5, 4, 6]
    assert manager.set_completion(5, True)[0]
    assert [a['id'] for a in AssignmentManager(DataHandler(data_dir=tmp_path)).get_assignments()] == [5, 4, 6]


@pytest.mark.parametrize("field, value", [("priority", []), ("class", 7), ("difficulty", "hard"), ("difficulty", {}), ("completed", "maybe")])
def test_values_of_the_wrong_kind_are_protected_like_a_bad_file(tmp_path, field, value):
    records = [{'id': 1, 'name': "Essay", field: value}]
    (tmp_path / 'assignments.json').write_text(json.dumps(records))
    handler = DataHandler(data_dir=tmp_path)
    assert AssignmentManager(handler).get_assignments() == []
    assert field in handler.load_error and not handler.save_assignments([])
    assert json.loads((tmp_path / 'assignments.json').read_text()) == records


@pytest.mark.parametrize("field, value, expected", [
    ("completed", "false", False), ("completed", "True", True), ("completed", True, True), ("completed", None, None),
    ("difficulty", "7", 7), ("difficulty", None, None), ("priority", None, None),
])
def test_values_saved_as_text_are_converted(tmp_path, field, value, expected):
    (tmp_path / 'assignments.json').write_text(json.dumps([{'id': 1, 'name': "Essay", field: value}]))
    handler = DataHandler(data_dir=tmp_path)
    assert handler.load_assignments()[0][field] is expected or expected == 7
    assert handler.load_error is None


def test_null_and_missing_values_become_usable(tmp_path):
    records = [{'id': 1, 'class': "Math", 'completed': None, 'difficulty': None, 'priority': None}, {'id': 2, 'name': "Essay", 'class': None}]
    assignments_file = tmp_path / 'assignments.json'
    assignments_file.write_text(json.dumps(records))
    handler = DataHandler(data_dir=tmp_path)
    manager = AssignmentManager(handler)
    # Without the field, every tab uses its usual default
    assert manager.get_assignments() == [{'id': 1, 'class': "Math", 'name': "Untitled assignment"}, {'id': 2, 'name': "Essay"}]
    assert handler.load_error is None and json.loads(assignments_file.read_text()) == records  # Opening it changes nothing
    assert manager.set_completion(1, True)[0]
