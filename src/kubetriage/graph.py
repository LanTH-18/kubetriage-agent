"""LangGraph workflow: triage → gather → verify → approval → execute."""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from kubetriage.nodes import (
    approval_prepare_node,
    execute_node,
    gather_node,
    triage_node,
    verify_node,
)
from kubetriage.state import TriageState

MAX_VERIFY_RETRIES = 2


def _route_after_verify(state: TriageState) -> Literal["gather", "approval", "failed"]:
    if state.get("verified"):
        return "approval"
    if state.get("verify_retries", 0) < MAX_VERIFY_RETRIES:
        return "gather"
    return "failed"


def _route_after_approval(state: TriageState) -> Literal["execute", "end_rejected"]:
    if state.get("approval") == "approved":
        return "execute"
    return "end_rejected"


def approval_gate_node(state: TriageState) -> dict:
    """Interrupt for Discord human-in-the-loop."""
    payload = {
        "service": state.get("service"),
        "alert_type": state.get("alert_type"),
        "root_cause": state.get("root_cause"),
        "evidence": state.get("evidence", [])[-5:],
        "message": "Approve remediation plan?",
    }
    decision = interrupt(payload)
    if isinstance(decision, dict):
        approved = decision.get("approved", False)
    else:
        approved = bool(decision)
    return {
        "approval": "approved" if approved else "rejected",
        "status_message": "Approved" if approved else "Rejected by operator",
    }


def failed_node(state: TriageState) -> dict:
    return {
        "status_message": (
            "Could not verify root cause within retry budget; escalation required"
        ),
        "approval": "rejected",
    }


def build_graph(*, checkpointer: MemorySaver | None = None):
    builder = StateGraph(TriageState)
    builder.add_node("triage", triage_node)
    builder.add_node("gather", gather_node)
    builder.add_node("verify", verify_node)
    builder.add_node("approval_prepare", approval_prepare_node)
    builder.add_node("approval_gate", approval_gate_node)
    builder.add_node("execute", execute_node)
    builder.add_node("failed", failed_node)

    builder.add_edge(START, "triage")
    builder.add_edge("triage", "gather")
    builder.add_edge("gather", "verify")
    builder.add_conditional_edges(
        "verify",
        _route_after_verify,
        {
            "gather": "gather",
            "approval": "approval_prepare",
            "failed": "failed",
        },
    )
    builder.add_edge("approval_prepare", "approval_gate")
    builder.add_conditional_edges(
        "approval_gate",
        _route_after_approval,
        {"execute": "execute", "end_rejected": END},
    )
    builder.add_edge("execute", END)
    builder.add_edge("failed", END)

    memory = checkpointer or MemorySaver()
    return builder.compile(checkpointer=memory)


def run_until_pause(
    service: str, thread_id: str, graph=None, *, checkpointer: MemorySaver | None = None
) -> tuple[dict, dict | Any | None]:
    """Run until human approval interrupt, failure, or completion.

    Returns (latest state values, interrupt_payload_or_none).
    """
    cp = checkpointer or MemorySaver()
    g = graph or build_graph(checkpointer=cp)
    config = {"configurable": {"thread_id": thread_id}}
    initial: TriageState = {"service": service, "thread_id": thread_id}
    latest: dict = {}
    interrupt_payload: str | None = None

    for chunk in g.stream(initial, config=config, stream_mode="updates"):
        if "__interrupt__" in chunk:
            raw = chunk["__interrupt__"]
            if raw and hasattr(raw[0], "value"):
                interrupt_payload = raw[0].value
            elif raw:
                interrupt_payload = raw[0]
        for _node, update in chunk.items():
            if _node != "__interrupt__" and isinstance(update, dict):
                latest = {**latest, **update}

    snapshot = g.get_state(config)
    if snapshot.values:
        latest = {**snapshot.values, **latest}
    if snapshot.next and not interrupt_payload:
        # interrupted without streaming __interrupt__ chunk on some versions
        for task in snapshot.tasks or []:
            if getattr(task, "interrupts", None):
                interrupt_payload = task.interrupts[0].value
                break
    return latest, interrupt_payload


def resume_after_approval(
    thread_id: str,
    approved: bool,
    graph=None,
    *,
    checkpointer: MemorySaver | None = None,
) -> dict:
    cp = checkpointer or MemorySaver()
    g = graph or build_graph(checkpointer=cp)
    config = {"configurable": {"thread_id": thread_id}}
    result = g.invoke(Command(resume={"approved": approved}), config=config)
    return dict(result)