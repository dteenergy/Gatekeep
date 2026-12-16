import pytest
from pathlib import Path
import subprocess


def pytest_configure(config: pytest.Config) -> None:
    """Register pytest markers used by Gatekeep's test suite."""
    config.addinivalue_line(
        "markers",
        'criterion(id): acceptance criterion covered by a test',
    )


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """Create a committed Git repository for integration tests."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "test@example.invalid"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "Test"],
        check=True,
    )
    (repo / "README.md").write_text("# Test\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-qm", "initial"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "branch", "-M", "main"],
        check=True,
    )
    return repo
