import hashlib
import json
from pathlib import Path

import pytest

from gatekeep.evidence import EvidenceError, EvidenceRecord
from gatekeep.engine import ScriptedFakeModel, TaskEngine


def valid_evidence() -> dict[str, object]:
    """Build complete evidence payload data."""
    return {
        "config_hash": "a" * 64,
        "contract_hashes": {"PRD.md": "b" * 64, "SPEC.md": "c" * 64},
        "base_commit": "d" * 40,
        "red_result": {"passed": True},
        "freeze_hashes": {"tests/test_feature.py": "e" * 64},
        "green_result": {"passed": True},
        "diff_stats": {"files": 2, "added": 30, "removed": 4},
        "loop_counts": {"red": 1, "green": 1, "review": 1},
        "no_progress_flags": [],
    }


@pytest.mark.criterion("AC-40")
def test_write_evidence_creates_complete_gatekeep_record(tmp_path: Path) -> None:
    evidence_file = tmp_path / "evidence.json"
    state_file = tmp_path / "state.json"

    engine = TaskEngine(
        state_file=state_file,
        model=ScriptedFakeModel([]),
    )
    record = EvidenceRecord.write_gatekeep(
        evidence_file=evidence_file,
        state_file=state_file,
        payload=valid_evidence(),
    )

    payload = json.loads(evidence_file.read_text(encoding="utf-8"))
    expected_hash = hashlib.sha256(
        evidence_file.read_bytes()
    ).hexdigest()

    assert record.content_hash == expected_hash
    assert payload["config_hash"] == "a" * 64
    assert payload["freeze_hashes"]["tests/test_feature.py"] == "e" * 64
    state_payload = json.loads(state_file.read_text(encoding="utf-8"))
    assert state_payload["evidence_hash"] == expected_hash
    assert engine.state.value == "SELECT"


@pytest.mark.criterion("AC-40")
def test_evidence_rejects_missing_required_fields(tmp_path: Path) -> None:
    evidence_file = tmp_path / "evidence.json"
    state_file = tmp_path / "state.json"
    payload = valid_evidence()
    del payload["contract_hashes"]

    with pytest.raises(EvidenceError, match="contract_hashes"):
        EvidenceRecord.write_gatekeep(
            evidence_file=evidence_file,
            state_file=state_file,
            payload=payload,
        )

    assert not evidence_file.exists()
