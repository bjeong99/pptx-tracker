"""
TrackerConfig — persistent state for the pptx-tracker session.

Reads and writes .pptx-tracker/config.json in the user's repo root.
This file tracks which PPTX is being tracked, where the JSON output lives,
and whether the user has staged changes (run `add` but not yet `commit`).
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

# The directory name within the repo root where tracker state is stored
CONFIG_DIR = ".pptx-tracker"

# The filename for the tracker configuration within CONFIG_DIR
CONFIG_FILE = "config.json"


class TrackerConfig(BaseModel):
    """
    Persistent state for the pptx-tracker session.

    Written to .pptx-tracker/config.json in the user's repo root.
    This file is committed to git so state survives across machines and
    can be shared when collaborating (v2 concern for now).
    """

    tracked_file: str = Field(
        ...,
        description=(
            "Basename of the tracked PPTX file (e.g., 'my-deck.pptx'). "
            "Relative to repo root. Single file enforced for MVP."
        ),
    )
    json_output: str = Field(
        ...,
        description=(
            "Repo-relative POSIX path to the JSON snapshot file "
            "(e.g., 'slides/my-deck.json')."
        ),
    )
    staged: bool = Field(
        False,
        description=(
            "True if the user has run `add` since the last `commit`. "
            "Reset to False after each successful commit."
        ),
    )


def load_config(repo_root: Path) -> TrackerConfig:
    """
    Read TrackerConfig from .pptx-tracker/config.json.

    The config file is written by `init` (when a PPTX is provided) and
    updated by `add` (staged=True) and `commit` (staged=False).

    Args:
        repo_root: Absolute path to the repo root directory.

    Returns:
        Parsed and validated TrackerConfig.

    Raises:
        FileNotFoundError: If .pptx-tracker/config.json does not exist.
            Caller should translate this to "No pptx-tracker repo found here."
        pydantic.ValidationError: If the config file is malformed.
    """
    config_path = repo_root / CONFIG_DIR / CONFIG_FILE

    if not config_path.exists():
        raise FileNotFoundError(
            f"No pptx-tracker config found at '{config_path}'. "
            "Run `pptx-tracker init` first."
        )

    with open(config_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    return TrackerConfig.model_validate(data)


def save_config(config: TrackerConfig, repo_root: Path) -> None:
    """
    Write TrackerConfig to .pptx-tracker/config.json.

    Creates .pptx-tracker/ if it does not exist. Serializes with 2-space
    indentation and a trailing newline (consistent with JSON schema rules).

    Args:
        config:    TrackerConfig instance to persist.
        repo_root: Absolute path to the repo root directory.

    Raises:
        OSError: If the file cannot be written (e.g., permission denied).
    """
    config_dir = repo_root / CONFIG_DIR
    config_dir.mkdir(parents=True, exist_ok=True)

    config_path = config_dir / CONFIG_FILE
    config_dict = config.model_dump()

    with open(config_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(config_dict, indent=2) + "\n")


def find_repo_root(start: Path) -> Path:
    """
    Walk up the directory tree from `start` to find the repo root.

    The repo root is the nearest ancestor directory that contains both
    `.git/` (a git repository) and `.pptx-tracker/` (a tracker config dir).
    This ensures we don't accidentally operate on a parent repo.

    Args:
        start: Directory to begin searching from (usually Path.cwd()).

    Returns:
        Absolute path to the repo root directory.

    Raises:
        FileNotFoundError: If no repo root is found before reaching the
            filesystem root. Callers should translate this to a plain-English
            "No pptx-tracker repository found here" message.
    """
    current = start.resolve()

    while True:
        has_git = (current / ".git").exists()
        has_tracker = (current / CONFIG_DIR).exists()

        if has_git and has_tracker:
            return current

        # Move up one directory level
        parent = current.parent
        if parent == current:
            # Reached the filesystem root without finding a repo
            raise FileNotFoundError(
                f"No pptx-tracker repository found in '{start}' or any parent directory. "
                "Run `pptx-tracker init` to create one."
            )
        current = parent
