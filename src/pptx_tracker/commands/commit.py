"""
`pptx-tracker commit` command implementation.

Snapshots the staged PPTX and creates a git commit. Serializes the PPTX to
JSON, stages the JSON and asset files, and runs the underlying git commit.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath

import click

from git.exc import GitCommandError

from pptx_tracker.git_wrapper.errors import translate_git_error
from pptx_tracker.git_wrapper.repo import GitRepo
from pptx_tracker.serializer.reader import PptxReader
from pptx_tracker.serializer.writer import DeckSnapshotSerializer
from pptx_tracker.state.tracker_config import TrackerConfig, find_repo_root, load_config, save_config
from pptx_tracker.utils import display
from pptx_tracker.utils.file_lock import FileLockError, check_not_locked
from pptx_tracker.validator.unsupported import UnsupportedElementChecker, UnsupportedElementError


@click.command("commit")
@click.option(
    "-m",
    "--message",
    default=None,
    help="Commit message.",
    prompt="Commit message",
    prompt_required=False,
)
def commit_command(message: str | None) -> None:
    """
    Snapshot the staged PPTX and create a git commit.

    Serializes the PPTX to JSON, stages the JSON and asset files,
    and runs the underlying git commit. Re-validates the PPTX at commit
    time in case the file was edited after staging.

    The `-m` flag is optional — if omitted, the tool prompts for a message
    interactively (see ARCHITECTURE.md §7.6).

    Args:
        message: The commit message shown to the user and stored in git.

    Raises:
        click.ClickException: If nothing is staged (staged=False in config).
        click.ClickException: If the PPTX file is locked (open in PowerPoint).
        click.ClickException: If unsupported elements are found.
        click.ClickException: If the underlying git commit fails.
    """
    # Guard: require a non-empty message (see ARCHITECTURE.md §7.6)
    if not message or not message.strip():
        raise click.ClickException(
            'A commit message is required. Use: pptx-tracker commit -m "your message"'
        )

    # Step 1: Find repo root and load config.
    try:
        repo_root = find_repo_root(Path.cwd())
    except FileNotFoundError:
        raise click.ClickException(
            "No pptx-tracker repository found here. Run `pptx-tracker init` first."
        )

    try:
        config = load_config(repo_root)
    except FileNotFoundError:
        raise click.ClickException(
            "No pptx-tracker repository found here. Run `pptx-tracker init` first."
        )

    # Step 2: Check staged flag — must have run `add` first.
    if not config.staged:
        raise click.ClickException(
            f"Nothing to commit. Run `pptx-tracker add {config.tracked_file}` "
            "first to stage your changes."
        )

    # Step 3: Resolve PPTX path and check file lock.
    pptx_path = repo_root / config.tracked_file
    if not pptx_path.exists():
        raise click.ClickException(
            f"Cannot find '{config.tracked_file}' in the current directory. "
            "Make sure the PPTX file is in the repo root."
        )

    try:
        check_not_locked(pptx_path)
    except FileLockError as e:
        raise click.ClickException(
            f"'{pptx_path.name}' is open in PowerPoint. "
            "Close the file and try again."
        )

    # Step 4: Re-validate for unsupported elements (file may have changed since `add`).
    try:
        checker = UnsupportedElementChecker()
        checker.check(pptx_path)
    except UnsupportedElementError as e:
        raise click.ClickException(e.message)
    except (PermissionError, OSError):
        raise click.ClickException(
            f"Cannot read '{pptx_path.name}' — it may be open in PowerPoint. "
            "Close the file and try again."
        )

    # Step 5: Serialize the PPTX to a DeckSnapshot.
    display.step("Serializing deck...")
    assets_dir = repo_root / "assets"
    reader = PptxReader()
    snapshot = reader.read(pptx_path, assets_dir)

    # Step 6: Write JSON to slides/<stem>.json and overwrite changed assets.
    display.step("Writing snapshot...")
    json_output_path = repo_root / config.json_output
    serializer = DeckSnapshotSerializer()
    serializer.to_json_file(snapshot, json_output_path)

    # Step 7: Stage the JSON file and all asset files.
    display.step("Staging files...")
    try:
        git_repo = GitRepo(repo_root)
    except Exception:
        raise click.ClickException(
            "Could not open git repository. Run `pptx-tracker init` first."
        )

    files_to_stage: list[Path] = [json_output_path]

    # Stage all image assets
    if assets_dir.exists():
        for asset_file in assets_dir.glob("*"):
            if asset_file.is_file():
                files_to_stage.append(asset_file)

    # Also stage the config (staged flag will change after commit)
    config_path = repo_root / ".pptx-tracker" / "config.json"
    if config_path.exists():
        files_to_stage.append(config_path)

    try:
        git_repo.add(*files_to_stage)
    except GitCommandError as e:
        raise click.ClickException(translate_git_error(e.stderr or str(e)))

    # Step 8: Git commit.
    display.step("Committing...")
    try:
        short_sha = git_repo.commit(message)
    except GitCommandError as e:
        raise click.ClickException(translate_git_error(e.stderr or str(e)))

    # Step 9: Reset staged=False and persist config.
    updated_config = TrackerConfig(
        tracked_file=config.tracked_file,
        json_output=config.json_output,
        staged=False,
    )
    save_config(updated_config, repo_root)

    # Step 10: Display success (see ARCHITECTURE.md §7.7).
    display.success(f"Committed: {message} ({short_sha}).")
