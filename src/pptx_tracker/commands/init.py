"""
`pptx-tracker init` command implementation.

Initializes a git repository in the current directory and optionally
tracks a PPTX file with an initial commit. Non-technical users run this
once per project to start tracking their deck.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import click

from pptx_tracker.git_wrapper.errors import translate_git_error
from pptx_tracker.git_wrapper.repo import GitRepo
from pptx_tracker.serializer.reader import PptxReader
from pptx_tracker.serializer.writer import DeckSnapshotSerializer
from pptx_tracker.state.tracker_config import TrackerConfig, save_config
from pptx_tracker.utils import display
from pptx_tracker.utils.file_lock import FileLockError, check_not_locked
from pptx_tracker.validator.unsupported import UnsupportedElementChecker, UnsupportedElementError


@click.command("init")
@click.argument("pptx_path", required=False, type=click.Path(exists=True, path_type=Path))
def init_command(pptx_path: Path | None) -> None:
    """
    Initialize a pptx-tracker repository in the current directory.

    If PPTX_PATH is provided, the file is serialized and an initial commit
    is made. If omitted, the git repo is created with no initial commit and
    no config.json is written (per ARCHITECTURE.md §7.8).

    Args:
        pptx_path: Optional path to a .pptx file to start tracking immediately.

    Raises:
        click.ClickException: If a git repo already exists here.
        click.ClickException: If the PPTX is open in PowerPoint (file locked).
        click.ClickException: If the PPTX contains unsupported elements.
    """
    repo_root = Path.cwd()

    # Step 1: Initialize the git repo. Raise in plain English if one already exists.
    try:
        git_repo = GitRepo.init(repo_root)
    except ValueError as e:
        raise click.ClickException(str(e))

    display.step("Initialized git repository.")

    # Step 2: Write .gitignore — PPTX files are never committed directly,
    # only the JSON serialization is committed.
    _write_gitignore(repo_root)

    # Step 3: Create .pptx-tracker/ directory (may hold config.json later)
    tracker_dir = repo_root / ".pptx-tracker"
    tracker_dir.mkdir(parents=True, exist_ok=True)

    if pptx_path is None:
        # No PPTX provided — create git repo only, do NOT write config.json
        # (see ARCHITECTURE.md §7.8 and §3.4 behavior contract step 4)
        # Stage and commit just the .gitignore so the repo has at least one commit
        try:
            git_repo.add(repo_root / ".gitignore")
            git_repo.commit("Initial commit")
        except Exception:
            # If there's nothing to commit (e.g., .gitignore already existed),
            # that's fine — the repo is initialized regardless
            pass

        display.success(
            "Initialized empty pptx-tracker repo. "
            "Run `pptx-tracker add <file.pptx>` to start tracking a deck."
        )
        return

    # A PPTX path was provided — serialize and commit it.

    # Step 4a-pre (from ARCHITECTURE.md §7.3): Check file lock before reading.
    try:
        check_not_locked(pptx_path)
    except FileLockError:
        raise click.ClickException(
            f"Cannot read '{pptx_path.name}' — it appears to be open in PowerPoint. "
            f"Close the file and run `pptx-tracker init {pptx_path.name}` again."
        )

    # Step 4a: Validate for unsupported elements.
    try:
        checker = UnsupportedElementChecker()
        checker.check(pptx_path)
    except UnsupportedElementError as e:
        raise click.ClickException(e.message)
    except (PermissionError, OSError) as e:
        raise click.ClickException(
            f"Cannot read '{pptx_path.name}' — it may be open in PowerPoint. "
            "Close the file and try again."
        )

    # Step 4b: Serialize the PPTX to a DeckSnapshot.
    display.step("Serializing deck...")
    assets_dir = repo_root / "assets"
    reader = PptxReader()
    snapshot = reader.read(pptx_path, assets_dir)

    # Step 4c: Write JSON to slides/<stem>.json and extract images to assets/.
    stem = pptx_path.stem  # e.g., "my-deck" from "my-deck.pptx"
    slides_dir = repo_root / "slides"
    slides_dir.mkdir(parents=True, exist_ok=True)
    json_output_path = slides_dir / f"{stem}.json"
    json_output_rel = str(PurePosixPath("slides") / f"{stem}.json")

    serializer = DeckSnapshotSerializer()
    serializer.to_json_file(snapshot, json_output_path)

    # Step 4d: Write TrackerConfig.
    config = TrackerConfig(
        tracked_file=pptx_path.name,
        json_output=json_output_rel,
        staged=False,
    )
    save_config(config, repo_root)

    # Step 4e: Stage all the files we just created.
    display.step("Staging files...")
    files_to_stage = [
        repo_root / ".gitignore",
        json_output_path,
        repo_root / ".pptx-tracker" / "config.json",
    ]

    # Stage all image assets that were extracted
    for asset_file in assets_dir.glob("*"):
        if asset_file.is_file():
            files_to_stage.append(asset_file)

    try:
        git_repo.add(*files_to_stage)
    except Exception as e:
        from git.exc import GitCommandError

        if isinstance(e, GitCommandError):
            raise click.ClickException(translate_git_error(e.stderr or str(e)))
        raise click.ClickException(f"Failed to stage files: {e}")

    # Step 4f: Make the initial commit.
    display.step("Committing...")
    try:
        short_sha = git_repo.commit("Initial commit")
    except Exception as e:
        from git.exc import GitCommandError

        if isinstance(e, GitCommandError):
            raise click.ClickException(translate_git_error(e.stderr or str(e)))
        raise click.ClickException(f"Failed to commit: {e}")

    # Step 5: Display success.
    display.success(
        f"Initialized pptx-tracker repo. '{pptx_path.name}' is now being tracked."
    )


def _write_gitignore(repo_root: Path) -> None:
    """
    Write a .gitignore file that excludes PPTX files and common Python artifacts.

    The PPTX is the canonical file that users edit in PowerPoint; it is never
    committed to git directly. Only the JSON serialization is committed.
    Also ignores PowerPoint temporary lock files (~$*.pptx, *.pptx~).

    Args:
        repo_root: The repo root directory where .gitignore is written.
    """
    gitignore_path = repo_root / ".gitignore"

    # If .gitignore already exists, read it and only append missing entries
    existing_content = ""
    if gitignore_path.exists():
        existing_content = gitignore_path.read_text(encoding="utf-8")

    entries = [
        "# PowerPoint files — tracked via pptx-tracker, not committed directly",
        "*.pptx",
        "*.pptx~",
        "~$*.pptx",
        "",
        "# Python",
        "__pycache__/",
        "*.py[cod]",
        ".venv/",
        "dist/",
        "*.egg-info/",
    ]

    # Write fresh .gitignore (overwrite if exists — init is authoritative)
    with open(gitignore_path, "w", encoding="utf-8") as f:
        f.write("\n".join(entries) + "\n")
