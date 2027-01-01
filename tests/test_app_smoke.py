"""Headless smoke test: build the real window, add an assignment, check the Assignments tab."""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from src.core.assignment_manager import AssignmentManager
from src.core.chatbot import Chatbot
from src.core.data_handler import DUE_TIME
from src.gui.app import HomeworkTrackerApp


@pytest.fixture(scope="module")
def window():
    """One window for every test here; repeatedly creating Tk windows in a process is unreliable on Windows."""
    import ttkbootstrap as ttkbs
    root = ttkbs.Window(themename="litera")
    yield root
    root.destroy()


@pytest.fixture
def isolated_app(tmp_path, monkeypatch, window):
    """Point every data path at a temp dir and skip downloading language models."""
    monkeypatch.setattr("src.core.data_handler.DATA_DIR", tmp_path)
    monkeypatch.setattr("src.core.chatbot.DATA_DIR", tmp_path)
    monkeypatch.setattr("src.core.chatbot.PERSISTENT_CHAT_LOG_FILE", tmp_path / "persistent_chat_log.json")
    monkeypatch.setattr("src.utils.paths.DATA_DIR", tmp_path)
    monkeypatch.setattr("src.utils.settings_manager.DATA_DIR", tmp_path)
    monkeypatch.setattr("src.utils.settings_manager.SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(Chatbot, "start_loading_models", lambda self: None)
    # The add/edit handlers pop message boxes; keep the test non-interactive
    monkeypatch.setattr("src.gui.app.messagebox.showinfo", lambda *args, **kwargs: None)
    monkeypatch.setattr("src.gui.app.messagebox.showerror", lambda *args, **kwargs: None)

    root = window
    root.style.theme_use("litera")
    app = HomeworkTrackerApp(root, {"theme": "litera", "assistant_model": None})
    root.update_idletasks()
    root.update()
    try:
        yield app, root, tmp_path
    finally:
        for widget in root.winfo_children():
            widget.destroy()


def _tree_names(app):
    tree = app.assignments_tab_instance.assignments_tree
    names = []
    for item_id in tree.get_children():
        values = tree.item(item_id, "values")
        names.append(values[1])  # Name column
    return names


def test_window_add_assignment_appears_on_assignments_tab(isolated_app):
    app, root, tmp_path = isolated_app
    assert app.assignments_tab_instance is not None
    assert _tree_names(app) == []
    assert not (tmp_path / "assignments.json").exists() or (
        tmp_path / "assignments.json").read_text(encoding="utf-8").strip() in ("", "[]")

    app.handle_add_assignment_request({
        "name": "Smoke Test Essay",
        "class": "English",
        "due_date": datetime(2030, 5, 1, 23, 59),
        "priority": "High",
        "difficulty": 6,
    })
    root.update_idletasks()
    root.update()

    assert _tree_names(app) == ["Smoke Test Essay"]
    saved = app.data_handler.load_assignments()
    assert [a["name"] for a in saved] == ["Smoke Test Essay"]
    assert "Smoke Test Essay" in (tmp_path / "assignments.json").read_text(encoding="utf-8")
    assert app.data_handler.load_error is None

def _add(app, *names):
    for name in names:
        app.assignment_manager.add_assignment({"name": name, "class": "English", "due_date": datetime(2030, 5, 1, 23, 59),
                                               "priority": "High", "difficulty": 6})
    app.refresh_all_tabs()


def _click_row(tree, row, **kwargs):
    x, y, width, height = tree.bbox(row)
    for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
        tree.event_generate(event, x=x + 5, y=y + height // 2, **kwargs)


def test_buttons_change_exactly_the_highlighted_assignment(isolated_app):
    app, root, _ = isolated_app
    _add(app, "First", "Second", "Third")
    tab = app.assignments_tab_instance
    app.notebook.select(tab)
    root.update()
    rows = tab.assignments_tree.get_children()
    _click_row(tab.assignments_tree, rows[0])
    _click_row(tab.assignments_tree, rows[2], state=0x0001)  # Shift+click
    root.update()
    highlighted = [tab.assignments_tree.item(row, "values")[1] for row in tab.assignments_tree.selection()]
    assert highlighted
    tab._set_selected_completion(True)
    assert [a["name"] for a in app.assignment_manager.get_assignments() if a["completed"]] == highlighted


def test_edit_dialog_keeps_changes_made_while_it_was_open(isolated_app, monkeypatch):
    app, root, _ = isolated_app
    _add(app, "Essay")
    tab = app.assignments_tab_instance
    essay = app.assignment_manager.get_assignments()[0]
    tab.assignments_tree.selection_set(tab.assignments_tree.get_children()[0])
    tab.assignments_tree.focus(tab.assignments_tree.get_children()[0])

    class EditDifficultyOnly:
        def __init__(self, parent, callbacks, assignment_to_edit):
            self.result = {key: assignment_to_edit[key] for key in ("id", "name", "class", "due_date", "priority", "completed")}
            self.result["difficulty"] = 9
            # The chatbot moves it before the user clicks Save
            app.assignment_manager.update_assignment({"id": essay["id"], "due_date": datetime(2030, 6, 1, 23, 59)})
    monkeypatch.setattr("src.gui.assignments_tab.AddAssignmentDialog", EditDifficultyOnly)
    tab._edit_selected_assignment()
    assert essay["difficulty"] == 9
    assert essay["due_date"] == datetime(2030, 6, 1, 23, 59)


def test_dashboard_moves_on_after_midnight(isolated_app, monkeypatch):
    import src.gui.app as app_module
    import src.gui.dashboard_tab as dashboard_module
    _, root, _ = isolated_app
    scheduled = []
    monkeypatch.setattr(root, "after", lambda ms, callback=None, *args: scheduled.append((ms, callback)))
    app = HomeworkTrackerApp(root, {"theme": "litera", "assistant_model": None})
    day_check = (app_module.DAY_CHECK_MS, app._check_for_new_day)
    assert scheduled.count(day_check) == 1
    now = datetime.now()
    app.assignment_manager.add_assignment({"name": "Essay", "class": "English", "priority": "High", "difficulty": 6,
                                           "due_date": datetime.combine(now.date(), DUE_TIME) + timedelta(days=1)})
    app.refresh_all_tabs()

    def headings():
        return [w.cget("text") for w in app.dashboard_tab_instance.summary_frame.winfo_children()]
    app._check_for_new_day()
    assert headings()[0].startswith("Due Tomorrow")

    class AnyDatetime(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class Tomorrow(datetime, metaclass=AnyDatetime):
        @classmethod
        def now(cls, tz=None):
            return now + timedelta(days=1)
    monkeypatch.setattr(app_module, "datetime", Tomorrow)
    monkeypatch.setattr(dashboard_module, "datetime", Tomorrow)
    app._check_for_new_day()
    assert headings()[0].startswith("Due Today")
    assert scheduled.count(day_check) == 3  # Each check schedules the next one


def test_chart_text_follows_a_theme_change(isolated_app):
    app, root, _ = isolated_app
    _add(app, "Essay")
    statistics = app.statistics_tab_instance
    statistics._initial_theme_setup()

    def text_colors():
        return {text.get_color() for text in statistics.ax_priority.texts} | {
            text.get_color() for text in statistics.ax_category.get_legend().get_texts()}
    light = text_colors()
    app.change_theme("darkly")
    assert text_colors() == {root.style.colors.fg} != light


def test_broken_records_open_with_an_error_instead_of_crashing(isolated_app):
    app, root, tmp_path = isolated_app
    (tmp_path / "assignments.json").write_text(
        '[{"id": 1, "name": null}, {"id": 2, "name": "No class", "class": null}]', encoding="utf-8")
    app.assignment_manager = AssignmentManager(app.data_handler)
    assert app.data_handler.load_error
    (tmp_path / "assignments.json").write_text('[{"id": 2, "name": "No class", "class": null}]', encoding="utf-8")
    app.assignment_manager.assignments = app.data_handler.load_assignments()
    app.assignments_tab_instance.assignments_provider = app.assignment_manager.get_assignments
    app.assignments_tab_instance.search_var.set("math")
    assert _tree_names(app) == []
    app.assignments_tab_instance.search_var.set("no class")
    assert _tree_names(app) == ["No class"]

def test_chat_history_skips_damaged_entries(isolated_app, monkeypatch):
    import src.gui.chat_history_dialog as history
    app, root, tmp_path = isolated_app
    log_file = tmp_path / "persistent_chat_log.json"
    log_file.write_text('[null, "text", {"session_id": "2026-10-01T09:00:00", "timestamp": "2026-10-01T09:00:00",'
                        ' "user_input": "list my assignments", "bot_response": "None"}]', encoding="utf-8")
    monkeypatch.setattr(history, "PERSISTENT_CHAT_LOG_FILE", log_file)
    dialog = history.ChatHistoryDialog(root, app)
    assert dialog.sessions_listbox.get(0, "end") == ("Session: 2026-10-01 09:00:00",)
    assert "list my assignments" in dialog.messages_display.get("1.0", "end")
    dialog.destroy()


@pytest.mark.parametrize("due_date", [datetime(2030, 5, 1, 14, 30), "sometime in may", None])
@pytest.mark.parametrize("new_date", [None, datetime(2030, 6, 2), datetime.now()])
def test_edit_dialog_only_changes_the_date_if_it_was_edited(isolated_app, monkeypatch, due_date, new_date):
    from src.gui.assignments_tab import AddAssignmentDialog
    app, root, _ = isolated_app
    _add(app, "Essay")
    tab = app.assignments_tab_instance
    essay = app.assignment_manager.get_assignments()[0]
    essay["due_date"] = due_date
    app.refresh_all_tabs()
    tab.assignments_tree.selection_set(tab.assignments_tree.get_children()[0])
    tab.assignments_tree.focus(tab.assignments_tree.get_children()[0])

    def use_dialog(dialog, _=None):
        dialog.difficulty_var.set(9)
        if new_date:
            dialog.due_date_entry.entry.delete(0, "end")
            dialog.due_date_entry.entry.insert(0, new_date.strftime("%Y-%m-%d"))
        dialog._on_save()
    monkeypatch.setattr(AddAssignmentDialog, "wait_window", use_dialog)
    monkeypatch.setattr("src.gui.assignments_tab.messagebox.showerror", lambda *args, **kwargs: None)
    tab._edit_selected_assignment()
    assert essay["difficulty"] == 9
    assert essay["due_date"] == (datetime.combine(new_date.date(), DUE_TIME) if new_date else due_date)


def test_no_data_message_goes_away_after_adding_from_another_tab(isolated_app):
    app, root, _ = isolated_app
    statistics = app.statistics_tab_instance
    statistics.refresh_charts()
    root.update()
    assert statistics.no_data_label.winfo_manager() and not statistics.canvas_widget.winfo_manager()
    _add(app, "Essay")  # While the Dashboard tab is open
    assert statistics.canvas_widget.winfo_manager() and not statistics.no_data_label.winfo_manager()
    app.assignment_manager.delete_assignment(app.assignment_manager.get_assignments()[0]["id"])
    app.refresh_all_tabs()
    assert statistics.no_data_label.winfo_manager() and not statistics.canvas_widget.winfo_manager()


@pytest.mark.parametrize("damaged", [
    b'{"session_id": [], "timestamp": "2026-12-31T12:00:00"}', b'{"session_id": null, "timestamp": null}', b'{"session_id": 5}',
])
def test_chat_history_opens_with_damaged_values(isolated_app, monkeypatch, damaged):
    import src.gui.chat_history_dialog as history
    app, root, tmp_path = isolated_app
    log_file = tmp_path / "persistent_chat_log.json"
    log_file.write_bytes(b'[' + damaged + b', {"session_id": "2026-10-01T09:00:00", "timestamp": "2026-10-01T09:00:00",'
                         b' "user_input": "list my assignments", "bot_response": "None"}]')
    monkeypatch.setattr(history, "PERSISTENT_CHAT_LOG_FILE", log_file)
    dialog = history.ChatHistoryDialog(root, app)
    assert dialog.sessions_listbox.get(0, "end") == ("Unknown Session", "Session: 2026-10-01 09:00:00")
    for row in (0, 1):
        dialog.sessions_listbox.selection_clear(0, "end")
        dialog.sessions_listbox.select_set(row)
        dialog._on_session_selected()
    assert "list my assignments" in dialog.messages_display.get("1.0", "end")
    log_file.write_bytes(b'["caf\xe9"]')  # Not UTF-8
    assert history.ChatHistoryDialog(root, app).sessions_listbox.size() == 0


def test_edit_dialog_opens_with_null_values(isolated_app, monkeypatch):
    from src.gui.assignments_tab import AddAssignmentDialog
    app, root, tmp_path = isolated_app
    (tmp_path / "assignments.json").write_text(
        '[{"id": 1, "name": "Essay", "class": "English", "completed": null, "difficulty": null}]', encoding="utf-8")
    record = AssignmentManager(app.data_handler).get_assignments()[0]
    monkeypatch.setattr(AddAssignmentDialog, "wait_window", lambda dialog, _=None: dialog._on_save())
    result = AddAssignmentDialog(root, {}, record).result
    assert (result["completed"], result["difficulty"]) == (False, 5)


def test_assignment_with_id_zero_can_be_changed(isolated_app, monkeypatch):
    app, _, _ = isolated_app
    _add(app, "Essay")
    essay = app.assignment_manager.get_assignments()[0]
    essay["id"] = 0
    app.handle_set_completion_request(essay, True)
    assert essay["completed"]
    monkeypatch.setattr("src.gui.app.messagebox.askyesno", lambda *args, **kwargs: True)
    app.handle_delete_assignment_request({"id": None, "name": "Essay"})
    assert app.assignment_manager.get_assignments() == [essay]
    app.handle_delete_assignment_request(essay)
    assert app.assignment_manager.get_assignments() == []


@pytest.mark.parametrize("primary, text", [("#2c3e50", "white"), ("#4582ec", "white"), ("#ffe08a", "black")])
def test_selected_chat_session_is_readable(isolated_app, monkeypatch, primary, text):
    import src.gui.chat_history_dialog as history
    app, root, tmp_path = isolated_app
    monkeypatch.setattr(history, "PERSISTENT_CHAT_LOG_FILE", tmp_path / "none.json")
    monkeypatch.setattr(type(root.style.colors), "get", lambda self, name: primary if name == "primary" else None)
    dialog = history.ChatHistoryDialog(root, app)
    dialog.on_theme_changed(False)
    assert dialog.sessions_listbox.cget("selectforeground") == text
    dialog.destroy()


@pytest.mark.parametrize("saved, used", [("no-such-theme", "litera"), ("darkly", "darkly")])
def test_unknown_saved_theme_falls_back_to_the_default(isolated_app, monkeypatch, saved, used):
    import main
    _, root, tmp_path = isolated_app
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"theme": saved}), encoding="utf-8")
    opened = []

    def only_one_window(themename):  # Like ttkbootstrap, which refuses a second one even if the first failed
        opened.append(themename)
        assert len(opened) == 1
        root.style.theme_use(themename)
        return root
    monkeypatch.setattr(main.ttkbs, "Window", only_one_window)
    monkeypatch.setattr(main.single_instance, "acquire", lambda: 1)
    started = []
    monkeypatch.setattr(main, "HomeworkTrackerApp", lambda window, settings: started.append(settings) or MagicMock())
    main.main()
    assert started == [{"theme": used}]
    assert json.loads(settings_file.read_text(encoding="utf-8")) == {"theme": used}
