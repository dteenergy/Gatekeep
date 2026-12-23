"""Configuration models and layered loading for Gatekeep."""

from copy import deepcopy
from fnmatch import fnmatch
import ipaddress
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
import yaml


class ConfigError(Exception):
    """Raised when Gatekeep configuration is invalid."""


def _validate_local_endpoint(endpoint: str) -> str:
    """Reject non-loopback or credentialed inference endpoints."""
    parsed = urlsplit(endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("endpoint must be a local HTTP endpoint")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("endpoint must be a local endpoint without credentials")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost":
        return endpoint
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError as error:
        raise ValueError("endpoint must resolve to a local loopback host") from error
    if not address.is_loopback:
        raise ValueError("endpoint must resolve to a local loopback host")
    return endpoint


class RoleConfig(BaseModel):
    """Configuration for one model role."""

    model_config = ConfigDict(extra="forbid")

    model: str = "local-model"
    endpoint: str | None = None
    num_ctx: int = Field(default=32768, gt=0)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_turns: int = Field(default=20, gt=0)
    timeout_s: int = Field(default=600, gt=0)

    @field_validator("endpoint")
    @classmethod
    def require_local_role_endpoint(cls, endpoint: str | None) -> str | None:
        """Reject non-loopback per-role inference endpoints."""
        if endpoint is None:
            return None
        return _validate_local_endpoint(endpoint)


class RolesConfig(BaseModel):
    """Model configuration for all Gatekeep roles."""

    model_config = ConfigDict(extra="forbid")

    coordinator: RoleConfig = Field(default_factory=RoleConfig)
    implementer: RoleConfig = Field(default_factory=RoleConfig)
    reviewer: RoleConfig = Field(default_factory=RoleConfig)


class ContractPaths(BaseModel):
    """Paths to contracts in a target repository."""

    model_config = ConfigDict(extra="forbid")

    prd: str = "docs/PRD.md"
    spec: str = "docs/SPEC.md"
    todo: str = "docs/TODO.md"
    memory: str = "docs/MEMORY.md"


class TargetWritePaths(BaseModel):
    """Write paths allowed for the Implementer."""

    model_config = ConfigDict(extra="forbid")

    implementer: list[str] = Field(default_factory=lambda: ["src/**", "tests/**"])

    @model_validator(mode="after")
    def protect_contract_paths(self) -> "TargetWritePaths":
        """Reject Implementer write patterns that can reach Gatekeep contracts."""
        protected_names = {"PRD.md", "SPEC.md", "TODO.md", "MEMORY.md"}
        protected_paths = {
            "PRD.md",
            "SPEC.md",
            "TODO.md",
            "MEMORY.md",
            "docs/PRD.md",
            "docs/SPEC.md",
            "docs/TODO.md",
            "docs/MEMORY.md",
        }
        protected_patterns = (
            "**",
            "*",
            "**/*",
        )

        for pattern in self.implementer:
            normalized = pattern.replace("\\", "/").rstrip("/")
            if normalized in protected_patterns:
                raise ValueError(
                    "violates invariant: Implementer write paths cannot include "
                    "contract files: PRD.md, SPEC.md, TODO.md or MEMORY.md"
                )
            if any(fnmatch(protected_path, normalized) for protected_path in protected_paths):
                raise ValueError(
                    "violates invariant: Implementer write paths cannot include "
                    "contract files"
                )
            if any(
                contract_name.lower() in normalized.lower()
                for contract_name in protected_names
            ):
                raise ValueError(
                    "violates invariant: Implementer write paths cannot include "
                    "contract files"
                )
        return self


class TargetConfig(BaseModel):
    """Target repository execution settings."""

    model_config = ConfigDict(extra="forbid")

    contracts: ContractPaths = Field(default_factory=ContractPaths)
    test_command: str = "pytest"
    write_paths: TargetWritePaths = Field(default_factory=TargetWritePaths)
    test_paths: list[str] = Field(default_factory=lambda: ["tests/**"])


class ConventionConfig(BaseModel):
    """Patterns used to identify project contracts and branches."""

    model_config = ConfigDict(extra="forbid")

    criterion_id: str = r"AC-[0-9]+"
    task_id: str = r"T[0-9]{3}"
    phase_id: str = r"Phase[0-9]+"
    branch: str = r"^feature/Phase\d+-T\d{3}-[A-Za-z0-9-]{1,40}$"

    @field_validator("criterion_id", "task_id", "phase_id", "branch")
    @classmethod
    def validate_regex(cls, pattern: str) -> str:
        """Validate that a convention pattern is a compilable regex."""
        try:
            re.compile(pattern)
        except re.error as error:
            raise ValueError(f"invalid regular expression: {error}") from error
        return pattern


class GitConfig(BaseModel):
    """Git settings for a target repository."""

    model_config = ConfigDict(extra="forbid")

    base_branch: str = "main"
    audit_dir: str = ".gatekeep"


class LoopConfig(BaseModel):
    """Maximum retry counts for task loop stages."""

    model_config = ConfigDict(extra="forbid")

    red_max: int = Field(default=2, gt=0)
    green_max: int = Field(default=3, gt=0)
    review_max: int = Field(default=2, gt=0)


class ReviewConfig(BaseModel):
    """Review scoring settings."""

    model_config = ConfigDict(extra="forbid")

    rubric: list[str] = Field(
        default_factory=lambda: [
            "coverage",
            "test_adequacy",
            "conformance",
            "scope",
            "code_quality",
        ]
    )
    min_score: int = Field(default=80, ge=0, le=100)
    blocking_fails_task: bool = Field(default=True)

    @field_validator("blocking_fails_task")
    @classmethod
    def must_keep_blocking_failures(cls, value: bool) -> bool:
        """Reject configuration that disables blocking review failures."""
        if value is not True:
            raise ValueError(
                "violates invariant: blocking_fails_task must remain true"
            )
        return value


class MemoryContextConfig(BaseModel):
    """Settings controlling contract context from MEMORY.md."""

    model_config = ConfigDict(extra="forbid")

    last_n: int = Field(default=10, ge=0)
    include_dependencies: bool = True


class GatekeepConfig(BaseModel):
    """Resolved Gatekeep configuration."""

    model_config = ConfigDict(extra="forbid")

    endpoint: str = "http://localhost:11434/v1"
    request_timeout_s: int = Field(default=600, gt=0)
    max_active_runs: int = Field(default=1, gt=0)
    roles: RolesConfig = Field(default_factory=RolesConfig)
    target: TargetConfig = Field(default_factory=TargetConfig)
    conventions: ConventionConfig = Field(default_factory=ConventionConfig)
    git: GitConfig = Field(default_factory=GitConfig)
    loops: LoopConfig = Field(default_factory=LoopConfig)
    review: ReviewConfig = Field(default_factory=ReviewConfig)
    memory_context: MemoryContextConfig = Field(default_factory=MemoryContextConfig)

    @field_validator("endpoint")
    @classmethod
    def require_local_endpoint(cls, endpoint: str) -> str:
        """Reject non-loopback inference endpoints."""
        return _validate_local_endpoint(endpoint)

    def role_endpoint(self, role: str) -> str:
        """Return the resolved loopback endpoint for a role."""
        role_config = getattr(self.roles, role.lower())
        return role_config.endpoint or self.endpoint


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Merge nested mappings while preserving unsupplied sibling values."""
    merged = deepcopy(base)
    for key, value in override.items():
        if (
            key in merged
            and isinstance(merged[key], dict)
            and isinstance(value, dict)
        ):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _read_yaml(path: Path) -> dict[str, Any]:
    """Read one YAML mapping and convert parser failures to ConfigError."""
    if not path.is_file():
        return {}

    try:
        with path.open("r", encoding="utf-8") as config_file:
            value = yaml.safe_load(config_file)
    except yaml.YAMLError as error:
        raise ConfigError(f"{path}: invalid YAML: {error}") from error
    except OSError as error:
        raise ConfigError(f"{path}: cannot read config: {error}") from error

    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{path}: YAML root must be a mapping")
    return value


def load_config(
    user_config: Path | str | None = None,
    project_config: Path | str | None = None,
) -> GatekeepConfig:
    """Load built-in, user, and project configuration in precedence order."""
    resolved: dict[str, Any] = {}

    if user_config is not None:
        resolved = _deep_merge(resolved, _read_yaml(Path(user_config)))
    if project_config is not None:
        resolved = _deep_merge(resolved, _read_yaml(Path(project_config)))

    try:
        return GatekeepConfig.model_validate(resolved)
    except ValidationError as error:
        details = []
        for issue in error.errors():
            key = ".".join(str(part) for part in issue["loc"])
            message = issue["msg"]
            if key == "target.write_paths":
                key = "target.write_paths.implementer"
            if key.startswith("loops."):
                message = f"violates invariant: loop limits must remain positive ({message})"
            details.append(f"{key}: {message}")
        raise ConfigError("; ".join(details)) from error
