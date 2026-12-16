from pathlib import Path

import pytest

from gatekeep.projects import ProjectRegistryError, RegisteredProject
import gatekeep.projects as projects


@pytest.mark.criterion("AC-76")
def test_add_project_creates_id_fingerprint_and_registry(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    registry_file = tmp_path / "registry.json"

    project = projects.add_project(
        registry_file=registry_file,
        repo_path=repo,
        alias="app",
        root_commit_hash="abc123",
        origin_url="https://example.invalid/repo.git",
    )

    assert isinstance(project, RegisteredProject)
    assert project.project_id.startswith("gk-")
    assert len(project.project_id) == 11
    assert project.alias == "app"
    assert "abc123" in project.fingerprint
    assert "example.invalid/repo.git" in project.fingerprint
    assert registry_file.is_file()
    assert (repo / ".gatekeep" / "project.yaml").is_file()


@pytest.mark.criterion("AC-77")
def test_aliases_are_unique(tmp_path: Path) -> None:
    registry_file = tmp_path / "registry.json"
    repo_one = tmp_path / "repo-one"
    repo_two = tmp_path / "repo-two"
    repo_one.mkdir()
    repo_two.mkdir()
    projects.add_project(registry_file, repo_one, "app", "111", None)

    with pytest.raises(ProjectRegistryError, match="alias"):
        projects.add_project(registry_file, repo_two, "app", "222", None)


@pytest.mark.criterion("AC-77")
def test_task_commands_require_alias() -> None:
    with pytest.raises(ProjectRegistryError, match="alias"):
        projects.resolve_task_project(alias=None)


@pytest.mark.criterion("AC-77")
def test_task_project_resolves_registered_alias(tmp_path: Path) -> None:
    registry_file = tmp_path / "registry.json"
    repo = tmp_path / "repo"
    repo.mkdir()
    registered = projects.add_project(
        registry_file, repo, "app", "abc123", None
    )

    resolved = projects.resolve_task_project(
        alias="app",
        registry_file=registry_file,
    )

    assert resolved == registered


@pytest.mark.criterion("AC-76")
def test_list_and_remove_projects(tmp_path: Path) -> None:
    registry_file = tmp_path / "registry.json"
    repo = tmp_path / "repo"
    repo.mkdir()
    projects.add_project(registry_file, repo, "app", "abc123", None)

    listed = projects.list_projects(registry_file)
    assert [project.alias for project in listed] == ["app"]

    removed = projects.remove_project(registry_file, "app")
    assert removed.alias == "app"
    assert projects.list_projects(registry_file) == []


@pytest.mark.criterion("AC-78")
def test_relink_succeeds_only_when_fingerprint_matches(tmp_path: Path) -> None:
    registry_file = tmp_path / "registry.json"
    old_repo = tmp_path / "old-repo"
    new_repo = tmp_path / "new-repo"
    old_repo.mkdir()
    new_repo.mkdir()
    projects.add_project(
        registry_file,
        old_repo,
        "app",
        "abc123",
        "https://example.invalid/repo.git",
    )

    relinked = projects.relink_project(
        registry_file=registry_file,
        alias="app",
        new_repo_path=new_repo,
        new_fingerprint="abc123|https://example.invalid/repo.git",
    )

    assert relinked.alias == "app"
    assert relinked.path == str(new_repo.resolve())


@pytest.mark.criterion("AC-78")
def test_relink_rejects_fingerprint_mismatch(tmp_path: Path) -> None:
    registry_file = tmp_path / "registry.json"
    old_repo = tmp_path / "old-repo"
    new_repo = tmp_path / "new-repo"
    old_repo.mkdir()
    new_repo.mkdir()
    projects.add_project(
        registry_file,
        old_repo,
        "app",
        "abc123",
        "https://example.invalid/repo.git",
    )

    with pytest.raises(ProjectRegistryError, match="fingerprint"):
        projects.relink_project(
            registry_file=registry_file,
            alias="app",
            new_repo_path=new_repo,
            new_fingerprint="different",
        )
