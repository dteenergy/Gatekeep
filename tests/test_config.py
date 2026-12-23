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


@pytest.mark.criterion("AC-4")
def test_blocking_fail_setting_cannot_be_disabled(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "review:\n  blocking_fails_task: false\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    assert "review.blocking_fails_task" in str(error.value)
    assert "invariant" in str(error.value).lower()


@pytest.mark.criterion("AC-4")
def test_loop_limits_cannot_be_disabled(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "loops:\n"
        "  red_max: 0\n"
        "  green_max: 0\n"
        "  review_max: 0\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    message = str(error.value)
    assert "loops.red_max" in message
    assert "invariant" in message.lower()


@pytest.mark.criterion("AC-4")
def test_implementer_cannot_write_contract_files(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "target:\n"
        "  write_paths:\n"
        "    implementer: [\"**\", \"SPEC.md\", \"PRD.md\"]\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        load_config(user_config=config_path)

    message = str(error.value)
    assert "target.write_paths.implementer" in message
    assert "contract" in message.lower()


@pytest.mark.criterion("AC-4")
@pytest.mark.parametrize(
    "endpoint",
    [
        "https://api.openai.com/v1",
        "http://example.com/v1",
        "file:///tmp/model",
    ],
)
def test_cloud_or_non_http_model_endpoint_is_rejected(
    tmp_path: Path,
    endpoint: str,
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(f"endpoint: {endpoint}\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="local"):
        load_config(user_config=config_path)


@pytest.mark.criterion("AC-18")
@pytest.mark.parametrize(
    "endpoint",
    [
        "http://localhost:11434/v1",
        "http://127.0.0.1:11434/v1",
        "http://[::1]:11434/v1",
    ],
)
def test_loopback_model_endpoint_is_accepted(
    tmp_path: Path,
    endpoint: str,
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(f"endpoint: {endpoint}\n", encoding="utf-8")

    assert load_config(user_config=config_path).endpoint == endpoint


@pytest.mark.criterion("AC-111")
def test_role_endpoint_defaults_to_top_level_endpoint(tmp_path: Path) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n",
        encoding="utf-8",
    )

    config = load_config(user_config=config_path)

    assert config.roles.coordinator.endpoint is None
    assert config.roles.implementer.endpoint is None
    assert config.roles.reviewer.endpoint is None
    assert config.role_endpoint("coordinator") == "http://127.0.0.1:11434/v1"
    assert config.role_endpoint("implementer") == "http://127.0.0.1:11434/v1"
    assert config.role_endpoint("reviewer") == "http://127.0.0.1:11434/v1"


@pytest.mark.criterion("AC-111")
def test_up_to_three_distinct_loopback_role_endpoints_are_accepted(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n"
        "roles:\n"
        "  coordinator:\n"
        "    model: coord-model\n"
        "    endpoint: http://127.0.0.1:11434/v1\n"
        "  implementer:\n"
        "    model: impl-model\n"
        "    endpoint: http://127.0.0.1:11435/v1\n"
        "  reviewer:\n"
        "    model: rev-model\n"
        "    endpoint: http://[::1]:11436/v1\n",
        encoding="utf-8",
    )

    config = load_config(user_config=config_path)

    assert config.role_endpoint("coordinator") == "http://127.0.0.1:11434/v1"
    assert config.role_endpoint("implementer") == "http://127.0.0.1:11435/v1"
    assert config.role_endpoint("reviewer") == "http://[::1]:11436/v1"


@pytest.mark.criterion("AC-111")
def test_project_override_merges_per_role_endpoint_without_clobbering_siblings(
    tmp_path: Path,
) -> None:
    user_config = tmp_path / "user.yaml"
    user_config.write_text(
        "endpoint: http://127.0.0.1:11434/v1\n"
        "roles:\n"
        "  implementer:\n"
        "    model: qwen-coder\n"
        "    num_ctx: 65536\n",
        encoding="utf-8",
    )
    project_config = tmp_path / "project.yaml"
    project_config.write_text(
        "roles:\n"
        "  implementer:\n"
        "    endpoint: http://127.0.0.1:11435/v1\n",
        encoding="utf-8",
    )

    config = load_config(
        user_config=user_config,
        project_config=project_config,
    )

    assert config.roles.implementer.model == "qwen-coder"
    assert config.roles.implementer.num_ctx == 65536
    assert config.role_endpoint("implementer") == "http://127.0.0.1:11435/v1"
    assert config.role_endpoint("coordinator") == "http://127.0.0.1:11434/v1"
    assert config.role_endpoint("reviewer") == "http://127.0.0.1:11434/v1"


@pytest.mark.criterion("AC-111")
@pytest.mark.parametrize(
    "endpoint",
    [
        "https://api.openai.com/v1",
        "http://10.0.0.5:11434/v1",
        "http://user:pass@127.0.0.1:11434/v1",
        "file:///tmp/model",
    ],
)
def test_non_loopback_or_credentialed_role_endpoint_is_rejected(
    tmp_path: Path,
    endpoint: str,
) -> None:
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        "roles:\n"
        "  implementer:\n"
        f"    endpoint: {endpoint}\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError, match="local"):
        load_config(user_config=config_path)
