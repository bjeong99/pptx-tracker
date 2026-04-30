"""
GitPython façade for pptx-tracker.

Exposes only the git operations pptx-tracker needs, hiding all GitPython
internals. All public methods raise GitCommandError on failure; callers
are responsible for translating those errors via errors.translate_git_error.
"""

from __future__ import annotations

from pathlib import Path

from git import InvalidGitRepositoryError, Repo
from git.exc import GitCommandError


class GitRepo:
    """
    Façade over GitPython exposing only the operations pptx-tracker needs.

    All methods raise GitCommandError (from GitPython) on failure.
    Callers are responsible for translating these to plain English via
    errors.translate_git_error.

    Instance is tied to a specific repo root directory. Use GitRepo.init()
    to create a new repo, or GitRepo(path) to attach to an existing one.
    """

    def __init__(self, repo_path: Path) -> None:
        """
        Attach to an existing git repo at repo_path.

        Does NOT create a new repo — use GitRepo.init() for that.

        Args:
            repo_path: Path to the repo root (directory containing .git/).

        Raises:
            InvalidGitRepositoryError: If repo_path is not a git repo.
        """
        # search_parent_directories=False means we only accept an exact repo root
        self._repo = Repo(str(repo_path), search_parent_directories=False)
        self._repo_path = repo_path

    @classmethod
    def init(cls, repo_path: Path) -> "GitRepo":
        """
        Initialize a new git repo at repo_path.

        Uses GitPython's Repo.init() which is equivalent to `git init`.
        Raises ValueError if a repo already exists at the path.

        Args:
            repo_path: Directory to initialize. Must exist.

        Returns:
            GitRepo instance wrapping the newly created repo.

        Raises:
            ValueError: If a git repo already exists at repo_path.
        """
        # Check if a repo already exists at this path
        try:
            Repo(str(repo_path), search_parent_directories=False)
            # If we get here, a repo already exists
            raise ValueError(
                f"A git repository already exists at '{repo_path}'. "
                "Run `pptx-tracker add <file.pptx>` to start tracking a file."
            )
        except InvalidGitRepositoryError:
            # No repo exists — proceed with initialization
            pass

        repo = Repo.init(str(repo_path))
        instance = cls.__new__(cls)
        instance._repo = repo
        instance._repo_path = repo_path
        return instance

    def add(self, *paths: Path) -> None:
        """
        Stage one or more files (equivalent to `git add <paths>`).

        Accepts Path objects, which are converted to strings relative to the
        repo root. Use absolute paths or paths relative to the current working
        directory — this method handles both.

        Args:
            *paths: One or more file paths to stage.

        Raises:
            GitCommandError: If any path does not exist or cannot be staged.
        """
        str_paths = [str(p) for p in paths]
        self._repo.index.add(str_paths)

    def commit(self, message: str) -> str:
        """
        Create a git commit with the given message.

        Equivalent to `git commit -m message`. Returns the short SHA of the
        new commit for display in success messages.

        Args:
            message: Commit message string. Must not be empty.

        Returns:
            The short SHA (first 8 characters) of the new commit.

        Raises:
            GitCommandError: If the commit fails (e.g., nothing staged).
            ValueError: If message is empty or whitespace-only.
        """
        if not message or not message.strip():
            raise ValueError("Commit message must not be empty.")

        commit_obj = self._repo.index.commit(message)
        return commit_obj.hexsha[:8]

    def push(self, remote: str = "origin", branch: str = "main") -> None:
        """
        Push to the named remote and branch.

        Equivalent to `git push <remote> <branch>`. Raises GitCommandError
        with the git stderr on failure — callers should translate via
        translate_git_error.

        Args:
            remote: Remote name. Default "origin".
            branch: Branch name. Default "main".

        Raises:
            GitCommandError: If push fails (auth error, rejected, etc.).
        """
        origin = self._repo.remote(remote)
        push_infos = origin.push(refspec=f"HEAD:{branch}")

        # Check for push errors in the push info list
        # GitPython returns push info objects even on failure (doesn't always raise)
        for info in push_infos:
            # PushInfo.ERROR flag is set on failure
            from git import PushInfo

            if info.flags & PushInfo.ERROR:
                raise GitCommandError(
                    ["git", "push"],
                    info.flags,
                    stderr=info.summary,
                )

    def pull(self, remote: str = "origin", branch: str = "main") -> None:
        """
        Pull from the named remote and branch.

        Equivalent to `git pull <remote> <branch>`. Raises GitCommandError on failure.

        Args:
            remote: Remote name. Default "origin".
            branch: Branch name. Default "main".

        Raises:
            GitCommandError: If pull fails.
        """
        origin = self._repo.remote(remote)
        origin.pull(branch)

    def show_head_file(self, repo_relative_path: str) -> str:
        """
        Return the contents of a file at HEAD without checking it out.

        Equivalent to `git show HEAD:<repo_relative_path>`. Used by the pull
        command to compare the local PPTX state against the last committed JSON.

        Args:
            repo_relative_path: Path to the file relative to repo root,
                                using forward slashes (POSIX style).

        Returns:
            File contents as a UTF-8 string.

        Raises:
            GitCommandError: If the file does not exist at HEAD or HEAD doesn't exist.
        """
        # Use git's cat-file / show command via GitPython's git.execute
        contents = self._repo.git.show(f"HEAD:{repo_relative_path}")
        return contents

    def has_remote(self, name: str = "origin") -> bool:
        """
        Check whether a remote with the given name exists in this repo.

        Used by push and pull commands to provide a clear error message before
        attempting a network operation that would fail with a confusing git error.

        Args:
            name: Remote name to look for. Default "origin".

        Returns:
            True if the remote exists, False otherwise.
        """
        return name in [remote.name for remote in self._repo.remotes]

    @property
    def repo_path(self) -> Path:
        """The root directory of this git repository."""
        return self._repo_path
