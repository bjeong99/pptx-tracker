"""
Git error translation table for pptx-tracker.

Maps raw git stderr strings to plain-English messages. Non-technical users
should never see raw git output. All git errors are passed through
translate_git_error() before being shown to the user.

Patterns are checked in order; the first match wins.
"""

import re
from typing import NamedTuple


class ErrorPattern(NamedTuple):
    """
    A compiled regex pattern and the plain-English message it maps to.

    The pattern is matched against the full git stderr string (case-insensitive).
    The message is shown directly to the user, so it must be in plain English.
    """

    pattern: re.Pattern[str]
    message: str


# Ordered list of error patterns. First match wins.
# Patterns are matched against the full git stderr string (case-insensitive).
# See ARCHITECTURE.md §3.14 for the full list and §7.10 for the push-rejection amendment.
GIT_ERROR_PATTERNS: list[ErrorPattern] = [
    ErrorPattern(
        re.compile(r"authentication failed|permission denied.*publickey", re.IGNORECASE),
        (
            "Authentication failed. Make sure your GitHub SSH key or personal access token "
            "is set up correctly. See: https://docs.github.com/en/authentication"
        ),
    ),
    # Push rejection — amended in ARCHITECTURE.md §7.10 to include data-loss warning
    ErrorPattern(
        re.compile(r"remote: error.*rejected|rejected.*non-fast-forward", re.IGNORECASE),
        (
            "Push rejected — the remote has changes you don't have locally. "
            "Run `pptx-tracker pull` first to get the latest version, then push again. "
            "Warning: after pulling, your deck will reflect the remote version. "
            "If you have uncommitted local changes, commit them before pulling."
        ),
    ),
    ErrorPattern(
        re.compile(
            r"could not resolve host|network.*unreachable|connection refused", re.IGNORECASE
        ),
        "Network error. Check your internet connection and try again.",
    ),
    ErrorPattern(
        re.compile(r"repository not found", re.IGNORECASE),
        (
            "Repository not found on GitHub. Check that the remote URL is correct "
            "and that you have access to the repository."
        ),
    ),
    ErrorPattern(
        re.compile(r"nothing to commit", re.IGNORECASE),
        "Nothing to commit. Run `pptx-tracker add my-deck.pptx` first to stage your changes.",
    ),
    ErrorPattern(
        re.compile(r"does not appear to be a git repository", re.IGNORECASE),
        "No pptx-tracker repository found here. Run `pptx-tracker init` first.",
    ),
]

# Fallback message when no pattern matches.
# Includes the raw stderr for debuggability, but frames it as an unexpected error.
FALLBACK_MESSAGE = (
    "An unexpected git error occurred: {stderr}\n"
    "If this persists, check that git is installed and try again."
)


def translate_git_error(stderr: str) -> str:
    """
    Convert a git stderr string to a plain-English message.

    Iterates GIT_ERROR_PATTERNS in order and returns the message for the
    first pattern that matches. If no pattern matches, returns a fallback
    message that includes the raw stderr (for debuggability).

    This function never raises — it always returns a string. If the
    stderr is empty or None, it returns the fallback with an empty stderr.

    Args:
        stderr: The raw stderr output from a failed git command.

    Returns:
        A plain-English string suitable for display to a non-technical user.
        Never raises.
    """
    # Normalize None or empty input to empty string
    if not stderr:
        stderr = ""

    for pattern, message in GIT_ERROR_PATTERNS:
        if pattern.search(stderr):
            return message

    # No pattern matched — return fallback with raw stderr
    return FALLBACK_MESSAGE.format(stderr=stderr.strip())
