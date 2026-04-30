"""
Rich-based console output helpers for pptx-tracker.

All user-visible output flows through this module. Never print directly to stdout/stderr
from command code — always use these functions so formatting stays consistent.
"""

from rich.console import Console

# Standard output console (writes to stdout)
_console = Console()

# Error console (writes to stderr so error output can be separated from success output)
_err_console = Console(stderr=True)


def success(message: str) -> None:
    """
    Print a success message in green to stdout.

    Used at the end of every command when the operation completed without errors.
    The message is wrapped in Rich green markup automatically — do not pass
    Rich markup tags in the message string.

    Args:
        message: Plain-English success message (no Rich markup).
    """
    _console.print(f"[green]{message}[/green]")


def error(message: str) -> None:
    """
    Print an error message in bold red to stderr.

    Used when an operation fails and we want to display the reason without
    raising an exception (e.g., supplementary context after a ClickException).
    For Click-level errors that stop execution, raise click.ClickException instead.

    Args:
        message: Plain-English error message (no Rich markup).
    """
    _err_console.print(f"[bold red]Error:[/bold red] {message}")


def info(message: str) -> None:
    """
    Print an informational message in the default terminal color to stdout.

    Used for neutral status messages that are not success or failure
    (e.g., "Tracking: my-deck.pptx" after init completes).

    Args:
        message: Plain-English informational message (no Rich markup).
    """
    _console.print(message)


def warn(message: str) -> None:
    """
    Print a warning message in yellow to stdout.

    Used when an operation succeeds but the user should be aware of something
    (e.g., the file had no slides, or skipped shapes were found).

    Args:
        message: Plain-English warning message (no Rich markup).
    """
    _console.print(f"[yellow]Warning:[/yellow] {message}")


def step(message: str) -> None:
    """
    Print a progress step in dim text, indicating an in-progress operation.

    Used for multi-step commands to show the user what's happening without
    cluttering the output with permanent messages. Examples: "Serializing...",
    "Staging files...", "Committing...".

    Args:
        message: Brief description of the current step (no Rich markup).
    """
    _console.print(f"[dim]{message}[/dim]")
