import pytest

from gatekeep.engine import TaskState
from gatekeep.tools import ToolPermissionError, ToolRegistry


@pytest.mark.criterion("AC-19")
def test_role_registry_allows_only_role_tools() -> None:
    registry = ToolRegistry()

    assert registry.execute("Coordinator", "SELECT", "read_file")
    assert registry.execute("Implementer", "RED", "write_file")
    assert registry.execute("Reviewer", "REVIEW", "submit_report")

    with pytest.raises(ToolPermissionError, match="not permitted"):
        registry.execute("Reviewer", "REVIEW", "write_file")


@pytest.mark.criterion("AC-19")
def test_unknown_tool_returns_permission_error() -> None:
    registry = ToolRegistry()

    with pytest.raises(ToolPermissionError, match="unknown tool"):
        registry.execute("Coordinator", "SELECT", "run_shell")


@pytest.mark.criterion("AC-24")
def test_registry_has_no_shell_or_arbitrary_command_tool() -> None:
    registry = ToolRegistry()

    assert "shell" not in registry.tool_names()
    assert "exec" not in registry.tool_names()
    assert "run_command" not in registry.tool_names()


@pytest.mark.criterion("AC-26")
def test_git_tools_are_restricted_to_branch_accept_and_reject_states() -> None:
    registry = ToolRegistry()

    assert registry.execute("Coordinator", "BRANCH", "create_branch")
    assert registry.execute("Coordinator", "ACCEPTING", "commit")
    assert registry.execute("Coordinator", "REJECTING", "commit")

    with pytest.raises(ToolPermissionError, match="state"):
        registry.execute("Coordinator", "RED", "create_branch")


@pytest.mark.criterion("AC-26")
def test_contract_tools_are_restricted_to_proposal_states() -> None:
    registry = ToolRegistry()

    assert registry.execute("Coordinator", "INSTRUCT", "propose_contract_edit")

    with pytest.raises(ToolPermissionError, match="state"):
        registry.execute("Implementer", "INSTRUCT", "propose_contract_edit")
