"""The gate is ONE implementation — derive and revalidate share it (#173).

``DeriverService._do_derive`` and ``RevalidatorService.revalidate`` used to
carry two copies of the same sequence (``run_checks`` → ``run_validations``
→ ``merge_gate_failures`` → ``update_trust_state`` → ``update_evidence``)
over the same inputs. Two copies drift **silently**: a criterion that
applies to only one of them, or a different order of the ``update_*``
calls, changes one path only — and nothing in the suite complains until a
real case behaves differently.

These tests pin the shared point (``memex.validators.validate.apply_gate``):

  - the derive path and the revalidate path reach the SAME verdict on the
    SAME node;
  - both write the SAME state columns (``trust_state``, ``check_failures``
    and ``evidence``) — so a mutation that skips ``update_evidence`` in the
    shared function turns both red;
  - a mutation at the shared seam (the deterministic checks suddenly
    failing) moves BOTH paths — so a service that kept a private copy of
    the sequence turns red too.

The judges are the fakes of ``tests/fake_llm_client.py`` — no network, no
real LLM (same family as ``test_validate_derivation.py``).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

from memex.checks import CheckResult
from memex.schemas import DerivationResult
from memex.services.derive import DeriverService
from memex.services.revalidate import RevalidatorService
from memex.store import Store
from tests.fake_llm_client import FakeJudge

# The parent (L0) content. The derived body quotes its first sentence
# verbatim, so D7 can ground the claim and one evidence record is written.
_PARENT = (
    "The memex system derives notes from source documents and records "
    "provenance edges. The source material covers the subject thoroughly."
)
_CLAIM = (
    "The memex system derives notes from source documents and records "
    "provenance edges."
)
_SYNTHESIS = "The memex system keeps one provenance edge for every note."
_PROSE = f"# Notes\n\n{_CLAIM}\n\n> Synthesis: {_SYNTHESIS}\n"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class _GroundedAgent(FakeJudge):
    """FakeJudge that also derives a body grounded in the parent content."""

    def derive(self, content=None, *, reference=None):
        return DerivationResult(
            prose=_PROSE, synthesis_statements=[_SYNTHESIS]
        )


def _seed_l0(store: Store, vault: Path) -> str:
    """A legacy raw_source L0 whose file carries the parent content."""
    l0_path = vault / "source.md"
    l0_path.write_text(_PARENT, encoding="utf-8")
    l0_id = str(uuid.uuid4())
    store.create_node(
        node_id=l0_id,
        kind="raw_source",
        depth=0,
        content_path=str(l0_path),
        created_at=_utcnow(),
    )
    return l0_id


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    return vault


def test_the_derive_path_writes_the_gate_state(tmp_path, monkeypatch):
    """The derive path writes trust_state, check_failures AND evidence."""
    monkeypatch.delenv("MEMEX_VALIDATION", raising=False)
    monkeypatch.delenv("MEMEX_JUDGE", raising=False)
    db_path = tmp_path / "memex.db"
    vault = _vault(tmp_path)

    with Store.open(db_path) as store:
        store.init_schema()
        agent = _GroundedAgent()
        result = DeriverService(store, vault, agent).derive(
            _seed_l0(store, vault)
        )
        node = store.get_node(result.id)

    assert result.status == "derived"
    assert result.trust_state == "auto-verified"
    assert result.check_failures == []
    assert node is not None
    assert node["trust_state"] == "auto-verified"
    assert node["check_failures"] == []
    # The evidence column is part of the gate's verdict: a shared function
    # that skipped update_evidence would leave it empty — and this test red.
    assert node["evidence"], "the gate must persist the grounded evidence"
    assert node["evidence"][0]["claim_index"] == 1


def test_the_revalidate_path_reaches_the_same_verdict(tmp_path, monkeypatch):
    """Revalidating the SAME node re-runs the same gate → same verdict."""
    monkeypatch.delenv("MEMEX_VALIDATION", raising=False)
    monkeypatch.delenv("MEMEX_JUDGE", raising=False)
    db_path = tmp_path / "memex.db"
    vault = _vault(tmp_path)
    agent = _GroundedAgent()

    with Store.open(db_path) as store:
        store.init_schema()
        derived = DeriverService(store, vault, agent).derive(
            _seed_l0(store, vault)
        )
        derived_node = store.get_node(derived.id)

    # Wipe the evidence column: the revalidate path must write it back —
    # a shared function that skipped update_evidence would leave it empty.
    with Store.open(db_path) as store:
        store.update_evidence(derived.id, [])
        assert store.get_node(derived.id)["evidence"] is None

        revalidated = RevalidatorService(store, agent).revalidate(derived.id)
        node = store.get_node(derived.id)

    assert revalidated.status == "revalidated"
    assert revalidated.trust_state == derived.trust_state
    assert revalidated.check_failures == derived.check_failures
    assert node is not None
    assert node["trust_state"] == derived_node["trust_state"]
    assert node["check_failures"] == derived_node["check_failures"]
    assert node["evidence"] == derived_node["evidence"]
    assert node["evidence"], "the gate must persist the grounded evidence"


def test_a_mutation_at_the_shared_seam_moves_both_paths(tmp_path, monkeypatch):
    """The shared seam is the only gate: a mutation there moves both paths."""
    monkeypatch.delenv("MEMEX_VALIDATION", raising=False)
    monkeypatch.delenv("MEMEX_JUDGE", raising=False)

    def _forced_failure(con, node_id, content_path):
        """The deterministic checks fail — the seam every path shares."""
        return CheckResult(
            passed=False, failures=["D?: MUTATION forced failure"]
        )

    monkeypatch.setattr(
        "memex.validators.validate.run_checks", _forced_failure
    )

    db_path = tmp_path / "memex.db"
    vault = _vault(tmp_path)
    agent = _GroundedAgent()

    with Store.open(db_path) as store:
        store.init_schema()
        derived = DeriverService(store, vault, agent).derive(
            _seed_l0(store, vault)
        )

    assert derived.trust_state == "draft"
    assert derived.check_failures == ["D?: MUTATION forced failure"]

    with Store.open(db_path) as store:
        revalidated = RevalidatorService(store, agent).revalidate(derived.id)

    assert revalidated.trust_state == "draft"
    assert revalidated.check_failures == ["D?: MUTATION forced failure"]
