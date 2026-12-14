from pathlib import Path

import pytest

from gatekeep.config import ConfigError, load_config


@pytest.mark.criterion("AC-3")
def test_invalid_config_names_key_and_reason(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("roles:\n  coordinator:\n    num_ctx: 0\n", encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    message = str(error.value)
    assert "roles.coordinator.num_ctx" in message
    assert "greater than" in message


@pytest.mark.criterion("AC-3")
def test_unknown_config_key_is_rejected(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("unexpected_setting: true\n", encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    assert "unexpected_setting" in str(error.value)


@pytest.mark.criterion("AC-3")
def test_malformed_yaml_names_failure(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text("roles: [\n", encoding="utf-8")

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    assert "config.yaml" in str(error.value)
    assert "YAML" in str(error.value)


@pytest.mark.criterion("AC-3")
@pytest.mark.criterion("AC-6")
def test_layered_loader_overrides_keys_without_replacing_siblings(
    tmp_path: Path,
) -> None:
    user_config = tmp_path / "config.yaml"
    user_config.write_text(
        "endpoint: http://localhost:1234/v1\n"
        "roles:\n"
        "  coordinator:\n"
        "    model: user-coordinator\n"
        "    num_ctx: 8192\n",
        encoding="utf-8",
    )
    project_config = tmp_path / "project.yaml"
    project_config.write_text(
        "roles:\n"
        "  coordinator:\n"
        "    model: project-coordinator\n",
        encoding="utf-8",
    )

    config = load_config(
        user_config=user_config,
        project_config=project_config,
    )

    assert config.endpoint == "http://localhost:1234/v1"
    assert config.roles.coordinator.model == "project-coordinator"
    assert config.roles.coordinator.num_ctx == 8192


@pytest.mark.criterion("AC-6")
def test_project_conventions_override_builtin_patterns(tmp_path: Path) -> None:
    project_config = tmp_path / "project.yaml"
    project_config.write_text(
        "conventions:\n"
        "  criterion_id: 'REQ-[0-9]+'\n"
        "  task_id: 'TASK-[0-9]{2}'\n"
        "  phase_id: 'Stage-[0-9]+'\n"
        "  branch: '^work/Stage\\\\d+-TASK\\\\d{2}-[A-Za-z0-9-]+$'\n",
        encoding="utf-8",
    )

    config = load_config(project_config=project_config)

    assert config.conventions.criterion_id == "REQ-[0-9]+"
    assert config.conventions.task_id == "TASK-[0-9]{2}"
    assert config.conventions.phase_id == "Stage-[0-9]+"
    assert config.conventions.branch.startswith("^work/")
