import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Register pytest markers used by Gatekeep's test suite."""
    config.addinivalue_line(
        "markers",
        'criterion(id): acceptance criterion covered by a test',
    )
