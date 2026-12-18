"""Tool registry and role/state permissions for Gatekeep."""


class ToolPermissionError(Exception):
    """Raised when a role cannot execute a tool."""


class ToolRegistry:
    """Registry for permission-checked model tools."""

    ROLE_TOOLS: dict[str, frozenset[str]] = {
        "Coordinator": frozenset({
            "read_file",
            "list_dir",
            "read_evidence",
            "create_branch",
            "checkout_branch",
            "submit_instructions",
            "validate_review",
            "submit_impact_report",
            "propose_contract_edit",
            "raise_spec_question",
            "tick_todo",
            "append_memory",
            "commit",
            "merge",
        }),
        "Implementer": frozenset({
            "read_file",
            "list_dir",
            "write_file",
            "run_tests",
            "object_to_test",
            "submit_done",
            "raise_spec_question",
        }),
        "Reviewer": frozenset({
            "read_file",
            "list_dir",
            "read_evidence",
            "submit_report",
            "raise_spec_question",
        }),
    }

    STATE_TOOLS: dict[str, frozenset[str]] = {
        "create_branch": frozenset({"BRANCH"}),
        "checkout_branch": frozenset({"BRANCH"}),
        "submit_instructions": frozenset({"INSTRUCT", "REJECTING"}),
        "validate_review": frozenset({"REVIEW_VALIDATE"}),
        "submit_report": frozenset({"REVIEW"}),
        "submit_done": frozenset({"RED", "GREEN"}),
        "submit_impact_report": frozenset({"REBASELINE"}),
        "propose_contract_edit": frozenset({"SELECT", "INSTRUCT", "REVIEW_VALIDATE", "BLOCKED"}),
        "raise_spec_question": frozenset({
            "SELECT", "BRANCH", "INSTRUCT", "RED", "RED_VERIFY",
            "GREEN", "GREEN_VERIFY", "REVIEW", "REVIEW_VALIDATE",
        }),
        "tick_todo": frozenset({"ACCEPTING"}),
        "append_memory": frozenset({"ACCEPTING"}),
        "commit": frozenset({"ACCEPTING", "REJECTING"}),
        "merge": frozenset({"ACCEPTING"}),
    }

    TERMINAL_TOOLS = frozenset({
        "submit_instructions",
        "submit_done",
        "submit_report",
        "submit_impact_report",
        "validate_review",
    })

    def tool_names(self) -> frozenset[str]:
        """Return every registered tool name."""
        names: set[str] = set()
        for role_tools in self.ROLE_TOOLS.values():
            names.update(role_tools)
        return frozenset(names)

    def execute(self, role: str, state: str, tool_name: str) -> bool:
        """Validate role and state permission for a tool call."""
        if tool_name not in self.tool_names():
            raise ToolPermissionError(f"unknown tool: {tool_name}")

        role_tools = self.ROLE_TOOLS.get(role)
        if role_tools is None:
            raise ToolPermissionError(f"unknown role: {role}")
        if tool_name not in role_tools:
            raise ToolPermissionError(
                f"tool {tool_name} is not permitted for role {role} "
                f"in state {state}"
            )

        allowed_states = self.STATE_TOOLS.get(tool_name)
        if allowed_states is not None and state not in allowed_states:
            raise ToolPermissionError(
                f"tool {tool_name} is not permitted in state {state}"
            )

        return True
