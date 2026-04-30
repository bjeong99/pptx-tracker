"""
`pptx-tracker pull` command implementation.

Pulls the latest commit from GitHub and reconstructs the PPTX so the user
can open it directly in PowerPoint. Blocks if there are uncommitted local
changes or staged-but-not-committed changes.
"""

from __future__ import annotations

from pathlib import Path

import click

from git.exc import GitCommandError

from pptx_tracker.git_wrapper.errors import translate_git_error
from pptx_tracker.git_wrapper.repo import GitRepo
from pptx_tracker.serializer.reader import PptxReader
from pptx_tracker.serializer.writer import DeckSnapshotSerializer, PptxWriter
from pptx_tracker.state.tracker_config import find_repo_root, load_config
from pptx_tracker.utils import display
from pptx_tracker.utils.file_lock import FileLockError, check_not_locked


@click.command("pull")
def pull_command() -> None:
    """
    Pull the latest commit from GitHub and reconstruct the PPTX.

    Detects uncommitted local changes before pulling. After a successful
    pull, reconstructs the PPTX from the updated JSON so the user can
    open it directly in PowerPoint.

    Raises:
        click.ClickException: If the user has staged but uncommitted changes.
        click.ClickException: If the local PPTX has uncommitted changes.
        click.ClickException: If the PPTX file is locked (open in PowerPoint).
        click.ClickException: If the git pull fails.
        click.ClickException: If reconstruction from JSON fails.
    """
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

    try:
        git_repo = GitRepo(repo_root)
    except Exception:
        raise click.ClickException(
            "Could not open git repository. Run `pptx-tracker init` first."
        )

    # Step 1a (from ARCHITECTURE.md §7.4): Check for origin remote.
    if not git_repo.has_remote("origin"):
        raise click.ClickException(
            "No GitHub remote configured. "
            "Add one with: git remote add origin <your-github-repo-url>"
        )

    # Step 1b (from ARCHITECTURE.md §7.11): Block if staged but not committed.
    if config.staged:
        raise click.ClickException(
            f"You have staged changes to '{config.tracked_file}' that haven't been "
            "committed yet. "
            f'Run `pptx-tracker commit -m "your message"` first, then pull.'
        )

    pptx_path = repo_root / config.tracked_file

    # Step 2: Check for uncommitted local changes.
    # Serialize the local PPTX in-memory and compare against HEAD's committed JSON.
    # If they differ, the user has local edits that haven't been committed.
    if pptx_path.exists():
        _check_no_uncommitted_changes(
            pptx_path=pptx_path,
            config_json_output=config.json_output,
            git_repo=git_repo,
            repo_root=repo_root,
        )

    # Step 3: Check file lock before pulling (pull will overwrite the PPTX).
    if pptx_path.exists():
        try:
            check_not_locked(pptx_path)
        except FileLockError:
            raise click.ClickException(
                f"'{pptx_path.name}' is open in PowerPoint. "
                "Close the file and try again."
            )

    # Step 4: Pull from remote.
    display.step("Pulling from GitHub...")
    try:
        git_repo.pull()
    except GitCommandError as e:
        raise click.ClickException(translate_git_error(e.stderr or str(e)))
    except Exception as e:
        raise click.ClickException(translate_git_error(str(e)))

    # Step 5: Load updated JSON from disk after pull.
    json_path = repo_root / config.json_output
    serializer = DeckSnapshotSerializer()
    try:
        snapshot = serializer.from_json_file(json_path)
    except Exception as e:
        raise click.ClickException(
            f"Failed to read the updated deck snapshot: {e}"
        )

    # Step 6: Reconstruct the PPTX from the updated JSON.
    display.step("Reconstructing deck...")
    assets_dir = repo_root / "assets"
    writer = PptxWriter()
    try:
        writer.write(snapshot, pptx_path, assets_dir)
    except FileNotFoundError as e:
        raise click.ClickException(
            f"Missing image asset during reconstruction: {e}"
        )
    except Exception as e:
        raise click.ClickException(
            f"Failed to reconstruct the deck: {e}"
        )

    # Step 7: Display success (see ARCHITECTURE.md §7.7).
    display.success(
        f"Pulled latest version. Open '{config.tracked_file}' in PowerPoint to see the changes."
    )


def _check_no_uncommitted_changes(
    pptx_path: Path,
    config_json_output: str,
    git_repo: GitRepo,
    repo_root: Path,
) -> None:
    """
    Block the pull if the local PPTX has changes that haven't been committed.

    Serializes the local PPTX in-memory (without writing to disk) and compares
    it against the JSON snapshot stored in HEAD. If they differ, the user has
    edits that would be silently overwritten by the pull.

    The comparison is done by comparing the model_dump() of both snapshots,
    excluding image content (assets are compared by hash, not binary).

    Args:
        pptx_path:          Path to the local PPTX file.
        config_json_output: Repo-relative POSIX path to the committed JSON.
        git_repo:           GitRepo instance for accessing HEAD.
        repo_root:          Repo root directory.

    Raises:
        click.ClickException: If the local PPTX differs from the committed JSON.
    """
    import tempfile

    # Serialize local PPTX to a temporary assets directory (in-memory comparison)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_assets = Path(tmp_dir) / "assets"
        tmp_assets.mkdir()

        try:
            reader = PptxReader()
            local_snapshot = reader.read(pptx_path, tmp_assets)
        except Exception:
            # If we can't read the local file, we can't compare — allow pull to proceed
            # (the file lock check below will catch actual lock issues)
            return

    # Load the committed JSON from HEAD
    try:
        head_json_str = git_repo.show_head_file(config_json_output)
    except GitCommandError:
        # HEAD doesn't have this file yet (fresh repo, first pull) — allow pull
        return

    try:
        serializer = DeckSnapshotSerializer()
        head_snapshot = serializer.from_json_string(head_json_str)
    except Exception:
        # Can't parse HEAD's JSON — allow pull to proceed
        return

    # Compare the two snapshots.
    # We compare using model_dump(exclude_none=True) which gives a stable dict representation.
    # Note: image content hashes are included in the comparison, so image changes are detected.
    local_dict = local_snapshot.model_dump(exclude_none=True)
    head_dict = head_snapshot.model_dump(exclude_none=True)

    if local_dict != head_dict:
        raise click.ClickException(
            f"You have uncommitted changes to `{pptx_path.name}`. "
            "Commit them first before pulling."
        )
