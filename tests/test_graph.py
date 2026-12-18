"""Graph and mock K8s smoke tests (no Discord / API keys)."""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver

from kubetriage.graph import build_graph, resume_after_approval, run_until_pause


def test_verify_and_interrupt_checkout_api():
    cp = MemorySaver()
    graph = build_graph(checkpointer=cp)
    thread_id = "test-checkout"

    state, payload = run_until_pause("checkout-api", thread_id, graph, checkpointer=cp)

    assert state.get("verified") is True
    assert state.get("alert_type") == "OOMKilled"
    assert payload is not None
    assert payload.get("service") == "checkout-api"


def test_resume_approve_writes_postmortem(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTMORTEM_DIR", str(tmp_path))
    cp = MemorySaver()
    graph = build_graph(checkpointer=cp)
    thread_id = "test-approve"

    state, payload = run_until_pause("catalog-worker", thread_id, graph, checkpointer=cp)
    assert state.get("verified") is True
    assert payload is not None

    final = resume_after_approval(thread_id, True, graph, checkpointer=cp)
    assert final.get("remediation_result", {}).get("ok") is True
    assert final.get("postmortem_path")
    assert tmp_path.joinpath(final["postmortem_path"].split("/")[-1]).exists() or list(
        tmp_path.glob("*.md")
    )


def test_unknown_service_fails_verify_budget():
    cp = MemorySaver()
    graph = build_graph(checkpointer=cp)
    state, payload = run_until_pause("does-not-exist", "t-unknown", graph, checkpointer=cp)
    assert payload is None
    assert "escalation" in state.get("status_message", "").lower() or state.get(
        "verify_retries", 0
    ) >= 2