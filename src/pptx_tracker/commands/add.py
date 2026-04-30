"""
`pptx-tracker add` command implementation.

Stages a PPTX file for the next commit. Performs an early unsupported-element
check so the user learns about problems before reaching the commit step.
"""

from __future__ import annotations

from pathlib import Path

import click

from pptx_tracker.state.tracker_config import TrackerConfig, find_repo_root, load_config, save_config
from pptx_tracker.utils import display
from pptx_tracker.validator.unsupported import UnsupportedElementChecker, UnsupportedElementError


@click.command("add")
@click.argument("pptx_path", type=click.Path(exists=True, path_type=Path))
def add_command(pptx_path: Path) -> None:
    """
    Stage a PPTX file for the next commit.

    Runs an early unsupported-element check as a hard block (see ARCHITECTURE.md §7.1)
    so the user learns about problems before reaching commit. Sets config.staged=True
    so the commit command knows something is waiting.

    Args:
        pptx_path: Path to the .pptx file to stage.

    Raises:
        click.ClickException: If no pptx-tracker repo is found.
        click.ClickException: If pptx_path does not match the tracked file
            (single-PPTX constraint, see ARCHITECTURE.md §7.9).
        click.ClickException: If the PPTX contains unsupported elements.
        click.ClickException: If the file is locked/unreadable (see ARCHITECTURE.md §7.2).
    """
    # Step 1: Find the repo root and load config.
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

    # Step 2: Verify the file matches the tracked file (single-PPTX constraint).
    # See ARCHITECTURE.md §7.9 for the specific error message.
    if pptx_path.name != config.tracked_file:
        raise click.ClickException(
            f"This repo is already tracking '{config.tracked_file}'. "
            "Only one PPTX file per repo is supported. "
            f"Run `pptx-tracker add {config.tracked_file}` instead."
        )

    # Step 2b (from ARCHITECTURE.md §7.2): Wrap element check in try/except for
    # OS-level errors (e.g., file locked by PowerPoint on Windows).
    # Step 3: Run the unsupported element check (hard block per §7.1).
    try:
        checker = UnsupportedElementChecker()
        checker.check(pptx_path)
    except UnsupportedElementError as e:
        # Build a message that frames this as an "early warning before commit"
        # per the PRD intent (see ARCHITECTURE.md §7.1)
        raise click.ClickException(
            f"Your deck contains elements that pptx-tracker doesn't support yet "
            f"({e.message.split('(e.g., ', 1)[-1].rstrip('.')} "
            f"Remove or replace them before staging. "
            f"Fix the deck in PowerPoint and run `pptx-tracker add {pptx_path.name}` again."
        )
    except (PermissionError, OSError):
        # File is locked by PowerPoint or otherwise unreadable (see §7.2)
        raise click.ClickException(
            f"Cannot read '{pptx_path.name}' — it may be open in PowerPoint. "
            "Close the file and try again."
        )

    # Step 4: Set staged=True and persist config.
    updated_config = TrackerConfig(
        tracked_file=config.tracked_file,
        json_output=config.json_output,
        staged=True,
    )
    save_config(updated_config, repo_root)

    # Step 5: Display success message (see ARCHITECTURE.md §7.7).
    display.success(
        f"Staged '{pptx_path.name}'. "
        f"Run `pptx-tracker commit -m \"your message\"` to save a snapshot."
    )
