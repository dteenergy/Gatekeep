from pathlib import Path

import pytest

from gatekeep.verifiers import (
    GreenVerification,
    RedVerification,
    VerificationError,
    verify_green,
    verify_red,
)


@pytest.mark.criterion("AC-37")
@pytest.mark.criterion("AC-38")
def test_red_pass_freezes_touched_test_files(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text(
        "@pytest.mark.criterion(\"AC-31\")\n"
        "def test_feature():\n"
        "    assert False\n",
        encoding="utf-8",
    )

    result = verify_red(
        changed_paths=("tests/test_feature.py",),
        test_paths=("tests/**",),
        new_tests=("tests/test_feature.py",),
        collected=True,
        failure_types={"tests/test_feature.py": "assertion"},
        preexisting_tests_passed=True,
        criterion_tests={"AC-31": ("tests/test_feature.py",)},
        packet_criteria=("AC-31",),
        touched_test_files=(test_file,),
    )

    assert isinstance(result, RedVerification)
    assert "tests/test_feature.py" in result.freeze_hashes
    assert len(result.freeze_hashes["tests/test_feature.py"]) == 64


@pytest.mark.criterion("AC-37")
@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {
                "changed_paths": ("src/feature.py",),
                "test_paths": ("tests/**",),
            },
            "test_paths",
        ),
        (
            {
                "changed_paths": ("tests/test_feature.py",),
                "test_paths": ("tests/**",),
                "collected": False,
            },
            "collected",
        ),
    ],
)
def test_red_scope_and_collection_failures(
    tmp_path: Path,
    kwargs: dict[str, object],
    message: str,
) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_feature():\n    assert False\n", encoding="utf-8")

    arguments = {
        "new_tests": ("tests/test_feature.py",),
        "failure_types": {"tests/test_feature.py": "assertion"},
        "preexisting_tests_passed": True,
        "criterion_tests": {"AC-31": ("tests/test_feature.py",)},
        "packet_criteria": ("AC-31",),
        "touched_test_files": (test_file,),
    }
    arguments.update(kwargs)

    with pytest.raises(VerificationError, match=message):
        verify_red(**arguments)


@pytest.mark.criterion("AC-37")
def test_red_rejects_collection_import_or_syntax_failure(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_feature():\n    assert False\n", encoding="utf-8")

    with pytest.raises(VerificationError, match="failure"):
        verify_red(
            changed_paths=("tests/test_feature.py",),
            test_paths=("tests/**",),
            new_tests=("tests/test_feature.py",),
            collected=True,
            failure_types={"tests/test_feature.py": "collection"},
            preexisting_tests_passed=True,
            criterion_tests={"AC-31": ("tests/test_feature.py",)},
            packet_criteria=("AC-31",),
            touched_test_files=(test_file,),
        )


@pytest.mark.criterion("AC-39")
def test_green_pass_requires_frozen_hashes_all_tests_and_scope(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_feature():\n    assert True\n", encoding="utf-8")
    import hashlib
    freeze_hashes = {
        "tests/test_feature.py": hashlib.sha256(test_file.read_bytes()).hexdigest()
    }

    result = verify_green(
        frozen_hashes=freeze_hashes,
        current_test_files={"tests/test_feature.py": test_file},
        all_tests_passed=True,
        changed_paths=("src/feature.py",),
        write_paths=("src/**", "tests/**"),
        preexisting_test_removed=False,
        preexisting_test_skipped=False,
    )

    assert isinstance(result, GreenVerification)


@pytest.mark.criterion("AC-39")
def test_green_rejects_changed_frozen_test(tmp_path: Path) -> None:
    test_file = tmp_path / "tests" / "test_feature.py"
    test_file.parent.mkdir()
    test_file.write_text("def test_feature():\n    assert True\n", encoding="utf-8")

    with pytest.raises(VerificationError, match="frozen"):
        verify_green(
            frozen_hashes={"tests/test_feature.py": "0" * 64},
            current_test_files={"tests/test_feature.py": test_file},
            all_tests_passed=True,
            changed_paths=("tests/test_feature.py",),
            write_paths=("src/**", "tests/**"),
            preexisting_test_removed=False,
            preexisting_test_skipped=False,
        )
