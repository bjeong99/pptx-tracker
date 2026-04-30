"""
`pptx-tracker push` command implementation.

Wraps `git push` to the GitHub remote. Translates all git errors to
plain English before showing them to the user.
"""

from __future__ import annotations

from pathlib import Path

import click

from git.exc import GitCommandError

from pptx_tracker.git_wrapper.errors import translate_git_error
from pptx_tracker.git_wrapper.repo import GitRepo
from pptx_tracker.state.tracker_config import find_repo_root, load_config
from pptx_tracker.utils import display


@click.command("push")
def push_command() -> None:
    """
    Push the latest commit to the GitHub remote.

    Wraps `git push`. Translates authentication and rejection errors
    to plain English before showing them to the user.

    Raises:
        click.ClickException: If no remote named 'origin' is configured.
        click.ClickException: If the push is rejected (non-fast-forward).
        click.ClickException: If authentication fails.
        click.ClickException: If any other git push error occurs.
    """
    # Step 1: Find repo root and load config (validates we're in a pptx-tracker repo).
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

    # Step 1a (from ARCHITECTURE.md §7.4): Check for origin remote before attempting push.
    if not git_repo.has_remote("origin"):
        raise click.ClickException(
            "No GitHub remote configured. "
            "Add one with: git remote add origin <your-github-repo-url>"
        )

    # Step 2: Push and translate any errors to plain English.
    display.step("Pushing to GitHub...")
    try:
        git_repo.push()
    except GitCommandError as e:
        raise click.ClickException(translate_git_error(e.stderr or str(e)))
    except Exception as e:
        # Catch any other error (e.g., network issues that don't produce GitCommandError)
        raise click.ClickException(translate_git_error(str(e)))

    # Step 3: Display success (see ARCHITECTURE.md §7.7).
    display.success("Pushed to GitHub successfully.")
