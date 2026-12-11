"""Safe, temporary shallow checkouts for Git repository URLs."""

from __future__ import annotations

import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit, urlunsplit

_SCP_GIT_URL = re.compile(r"^[^/\\s@]+@[^/\\s:]+:.+$")


def canonical_git_url(url: str) -> str:
    """Validate a remote URL and normalize superficial URL differences."""
    candidate = url.strip()
    if _SCP_GIT_URL.fullmatch(candidate):
        return candidate.rstrip("/")
    parts = urlsplit(candidate)
    if parts.scheme not in {"https", "ssh"} or not parts.hostname:
        raise ValueError("Git URL must use HTTPS or SSH (for example https://github.com/org/repo.git)")
    if parts.password or (parts.username and parts.scheme != "ssh"):
        raise ValueError("Do not include credentials in the Git URL; configure Git credentials separately")
    if parts.query or parts.fragment:
        raise ValueError("Git URLs must not include query strings or fragments")
    if parts.path in {"", "/"}:
        raise ValueError("Git URL must include a repository path")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


class GitRepositorySource:
    """Clone a remote's default branch into a temporary checkout for scanning."""

    def __init__(self, url: str, timeout: int = 300):
        self.url = canonical_git_url(url)
        self.timeout = timeout
        self.repository_id = f"git:{self.url}"

    @contextmanager
    def checkout(self) -> Iterator[Path]:
        with tempfile.TemporaryDirectory(prefix="reporadar-git-") as temp_dir:
            destination = Path(temp_dir) / "checkout"
            try:
                completed = subprocess.run(
                    ["git", "clone", "--depth", "1", "--", self.url, str(destination)],
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    check=False,
                )
            except FileNotFoundError as exc:
                raise RuntimeError("Git is required to scan a repository URL; install Git and retry") from exc
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(f"Git clone exceeded the {self.timeout}-second timeout") from exc
            if completed.returncode:
                detail = completed.stderr.strip() or completed.stdout.strip() or "unknown Git error"
                raise RuntimeError(f"Could not clone {self.url}: {detail}")
            yield destination
