"""
Platform-aware file lock detection for pptx-tracker.

Detects whether a PPTX file is currently open in PowerPoint (or another app)
before attempting to read or write it. Prevents confusing OS errors by surfacing
a clear plain-English message.

Platform behavior:
- macOS / Linux: Uses fcntl.flock with LOCK_EX | LOCK_NB. If the lock attempt
  raises BlockingIOError, the file is held by another process.
- Windows: PowerPoint creates a lock file named ~$<filename>.pptx in the same
  directory. We check for that file first, then fall back to attempting an
  exclusive open (which raises PermissionError on Windows when the file is locked).
"""

import sys
from pathlib import Path


class FileLockError(Exception):
    """
    Raised when a PPTX file is open in another application (e.g., PowerPoint).

    Attributes:
        path:    Path to the locked file.
        message: Plain-English message suitable for display to the user.
    """

    def __init__(self, path: Path) -> None:
        """
        Build a plain-English error message for the locked file.

        Args:
            path: Path to the file that is locked.
        """
        self.path = path
        self.message = (
            f"'{path.name}' appears to be open in PowerPoint. "
            "Close the file in PowerPoint and try again."
        )
        super().__init__(self.message)


def is_locked(path: Path) -> bool:
    """
    Detect whether a file is currently open/locked by another process.

    Implementation details by platform:
    - macOS/Linux: Opens the file in read mode, then tries to acquire an
      exclusive advisory lock using fcntl.flock with LOCK_EX | LOCK_NB.
      If this raises BlockingIOError (or OSError with EWOULDBLOCK), the file
      is held by another process.
    - Windows: Checks for the PowerPoint lock file (~$<filename>.pptx) in
      the same directory first (this is the most reliable signal). Then
      falls back to attempting to open the file exclusively; a PermissionError
      means the file is locked.

    Args:
        path: Path to the file to check.

    Returns:
        True if the file is locked by another process, False otherwise.

    Raises:
        FileNotFoundError: If the file does not exist at the given path.
    """
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if sys.platform == "win32":
        return _is_locked_windows(path)
    else:
        return _is_locked_posix(path)


def _is_locked_posix(path: Path) -> bool:
    """
    Check for a file lock on macOS or Linux using fcntl.flock.

    Opens the file in read-only mode, then tries to acquire an exclusive
    non-blocking lock. If another process holds the lock, this raises
    BlockingIOError and we return True.

    Args:
        path: Path to the file to check.

    Returns:
        True if locked, False if the lock was acquired (file is free).
    """
    import fcntl

    try:
        with open(path, "rb") as f:
            # LOCK_EX = exclusive lock, LOCK_NB = non-blocking (raises immediately if can't lock)
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            # If we got here, the lock was acquired — the file is free
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)  # Release immediately
            return False
    except BlockingIOError:
        # Another process holds the lock
        return True
    except OSError as e:
        # Some OSError codes (e.g., EWOULDBLOCK on some kernels) also mean locked
        import errno

        if e.errno in (errno.EWOULDBLOCK, errno.EACCES):
            return True
        # Other OS errors (e.g., permission to read the file itself) — not a lock issue
        return False


def _is_locked_windows(path: Path) -> bool:
    """
    Check for a file lock on Windows.

    First checks for PowerPoint's companion lock file (~$<filename>.pptx),
    which PowerPoint creates when the file is open. Then falls back to
    attempting to open the file; a PermissionError means it's locked.

    Args:
        path: Path to the file to check.

    Returns:
        True if locked, False otherwise.
    """
    # PowerPoint on Windows creates a "~$" prefixed lock file alongside the open file
    lock_file = path.parent / f"~${path.name}"
    if lock_file.exists():
        return True

    # Fallback: try to open with exclusive access
    try:
        with open(path, "rb"):
            return False
    except PermissionError:
        return True


def check_not_locked(path: Path) -> None:
    """
    Raise FileLockError if the file is locked by another process.

    Convenience wrapper around is_locked() that converts the boolean
    result into an exception. Use this in commands before reading or
    writing the PPTX file to give the user a clear error message.

    Args:
        path: Path to the file to check.

    Raises:
        FileLockError: If the file is currently locked.
        FileNotFoundError: If the file does not exist.
    """
    if is_locked(path):
        raise FileLockError(path)
