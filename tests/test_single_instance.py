import errno
import os
from unittest.mock import MagicMock

from src.utils import single_instance


def test_second_acquire_fails_until_first_is_released(tmp_path):
    lock_file = tmp_path / "data" / "instance.lock"
    first = single_instance.acquire(lock_file)
    assert first is not None
    assert single_instance.acquire(lock_file) is None
    os.close(first)
    second = single_instance.acquire(lock_file)
    assert second is not None
    os.close(second)


def test_second_copy_shows_an_error_and_does_not_open(tmp_path, monkeypatch):
    """Each copy keeps its own list, so the last one to save would erase what the other one added."""
    import main
    monkeypatch.setattr(single_instance, "LOCK_FILE", tmp_path / "instance.lock")
    monkeypatch.setattr(main, "load_app_settings", lambda: {"theme": "litera"})
    opened, errors = [], []

    class FakeApp:
        def __init__(self, root, settings):
            opened.append("window")

        def run(self):
            opened.append("ran")
    monkeypatch.setattr(main, "HomeworkTrackerApp", FakeApp)
    monkeypatch.setattr(main.tk, "Tk", MagicMock())
    monkeypatch.setattr(main.ttkbs, "Window", MagicMock())
    monkeypatch.setattr(main.messagebox, "showerror", lambda title, message, **kwargs: errors.append(title))

    other_copy = single_instance.acquire(tmp_path / "instance.lock")
    main.main()
    assert opened == [] and errors == ["Already Running"]

    os.close(other_copy)
    main.main()
    assert opened == ["window", "ran"] and len(errors) == 1
    os.close(single_instance._held_lock_fd)



def test_read_only_lock_file_still_works(tmp_path):
    lock_file = tmp_path / "instance.lock"
    lock_file.touch()
    lock_file.chmod(0o400)
    try:
        first = single_instance.acquire(lock_file)
        assert first is not None
        assert single_instance.acquire(lock_file) is None
        os.close(first)
    finally:
        lock_file.chmod(0o600)


def test_opens_with_a_warning_if_the_lock_cannot_be_used(tmp_path, monkeypatch):
    """e.g. a data folder on a network drive that doesn't support locks. No other copy is known to be open."""
    import main
    monkeypatch.setattr(single_instance, "LOCK_FILE", tmp_path / "instance.lock")
    monkeypatch.setattr(main, "load_app_settings", lambda: {"theme": "litera"})
    monkeypatch.setattr(main, "HomeworkTrackerApp", MagicMock())
    monkeypatch.setattr(main.tk, "Tk", MagicMock())
    monkeypatch.setattr(main.ttkbs, "Window", MagicMock())
    shown = []
    for name in ("showerror", "showwarning"):
        monkeypatch.setattr(main.messagebox, name, lambda title, message, **kwargs: shown.append(title))

    def unsupported(*args):
        raise OSError(errno.ENOLCK, "No locks available")
    if single_instance.sys.platform == "win32":
        monkeypatch.setattr(single_instance.msvcrt, "locking", unsupported)
    else:
        monkeypatch.setattr(single_instance.fcntl, "flock", unsupported)
    main.main()
    assert shown == ["Can't Check for Another Copy"]
    main.HomeworkTrackerApp.return_value.run.assert_called_once()
