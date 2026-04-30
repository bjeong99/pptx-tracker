"""
pptx-tracker CLI entry point.

Defines the top-level Click group and registers all five subcommands.
The entry point `pptx-tracker` in pyproject.toml points to `pptx_tracker.cli:cli`.
"""

import click

from pptx_tracker.commands.add import add_command
from pptx_tracker.commands.commit import commit_command
from pptx_tracker.commands.init import init_command
from pptx_tracker.commands.pull import pull_command
from pptx_tracker.commands.push import push_command


@click.group()
@click.version_option(package_name="pptx-tracker")
def cli() -> None:
    """
    pptx-tracker — version control for PowerPoint files.

    Run a command with --help for usage details.
    """
    ...


# Register all five subcommands with the CLI group.
# Each is defined in its own file under commands/ for separation of concerns.
cli.add_command(init_command)
cli.add_command(add_command)
cli.add_command(commit_command)
cli.add_command(push_command)
cli.add_command(pull_command)
