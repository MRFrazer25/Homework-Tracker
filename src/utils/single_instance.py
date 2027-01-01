"""Allows only one copy of the app to run at a time.

Each copy keeps its own list of assignments and saves all of it, so with two copies open the last
one to save would erase what was added or changed in the other.
"""

import errno
import os
import sys
from pathlib import Path

from src.utils.paths import DATA_DIR

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

LOCK_FILE = DATA_DIR / "instance.lock"

# Kept open for as long as the app runs, because closing it releases the lock
_held_lock_fd = None


def acquire(lock_file=None):
    """
    Locks the lock file. The OS releases the lock when the app exits, even if it crashes.

    Returns:
        int | None: The lock's file descriptor, or None if another copy of the app holds the lock.

    Raises:
        OSError: If the file can't be locked for another reason, e.g. a network drive without locks.
    """
    global _held_lock_fd
    lock_file = Path(lock_file or LOCK_FILE)
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock_file, os.O_RDWR | os.O_CREAT, 0o600)
    except PermissionError:
        fd = os.open(lock_file, os.O_RDONLY)  # Nothing is written to it, so a read-only file works too
    try:
        if sys.platform == "win32":
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        os.close(fd)
        if e.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return None
        raise
    _held_lock_fd = fd
    return fd
