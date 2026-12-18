"""LangGraph node implementations."""

from __future__ import annotations

import os
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from kubetriage import mock_k8s, tools
from kubetriage.state import TriageState


def _llm() -> ChatOpenAI | None:
    try:
        return ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0)
    except Exception:
        return None


def triage_node(state: TriageState) -> dict:
    service = state["service"]
    scenario = mock_k8s.get_scenario(service)
    calls: list[dict] = []

    if not scenario:
        msg = (
            f"Unknown service {service!r}. Try one of: {', '.join(mock_k8s.list_services())}"
        )
        return {
            "alert_type": "CrashLoop",
            "root_cause": msg,
            "status_message": msg,
            "verify_retries": 0,
            "gather_round": 0,
            "verified": False,
            "approval": "rejected",
        }

    alert_type = scenario.alert_type
    root = f"Preliminary classification for {service}: {alert_type}"

    llm = _llm()
    if llm and os.getenv("OPENAI_API_KEY"):
        prompt = (
            f"Service: {service}\nHint: {alert_type}\n"
            f"Exit reason: {scenario.last_exit_reason}\n"
            "In one sentence, state the likely root cause category."
        )
        try:
            reply = llm.invoke(
                [
                    SystemMessage(content="You are a Kubernetes SRE triaging an alert."),
                    HumanMessage(content=prompt),
                ]
            )
            root = reply.content.strip() or root
        except Exception:
            pass

    status = pod = tools.get_pod_status(service)
    calls.append(tools.record_tool_call("get_pod_status", {"service": service}, pod))

    return {
        "alert_type": alert_type,
        "root_cause": root,
        "status_message": f"Triage complete: {alert_type}",
        "evidence": [f"[triage] {root}"],
        "verify_retries": state.get("verify_retries", 0),
        "gather_round": state.get("gather_round", 0),
        "verified": False,
        "approval": "pending",
        "mcp_tool_calls": calls,
    }


def gather_node(state: TriageState) -> dict:
    service = state["service"]
    alert_type = state.get("alert_type", "CrashLoop")
    round_no = state.get("gather_round", 0) + 1
    calls: list[dict] = []
    evidence_chunks: list[str] = []

    pod = tools.get_pod_status(service)
    calls.append(tools.record_tool_call("get_pod_status", {"service": service}, pod))
    evidence_chunks.append(f"[gather r{round_no}] pod_status: {pod}")

    logs = tools.get_pod_logs(service, tail_lines=80)
    calls.append(
        tools.record_tool_call("get_pod_logs", {"service": service, "tail_lines": 80}, logs)
    )
    if logs.get("found"):
        evidence_chunks.append(f"[gather r{round_no}] logs:\n{logs.get('logs', '')}")

    runbook = tools.get_runbook(str(alert_type))
    calls.append(tools.record_tool_call("get_runbook", {"alert_type": alert_type}, runbook))
    if runbook.get("found"):
        evidence_chunks.append(
            f"[gather r{round_no}] runbook excerpt:\n{runbook.get('markdown', '')[:400]}..."
        )

    return {
        "gather_round": round_no,
        "evidence": evidence_chunks,
        "status_message": f"Gathered evidence (round {round_no})",
        "mcp_tool_calls": calls,
    }


def verify_node(state: TriageState) -> dict:
    service = state["service"]
    scenario = mock_k8s.get_scenario(service)
    retries = state.get("verify_retries", 0)

    if not scenario:
        return {
            "verified": False,
            "verify_retries": retries + 1,
            "status_message": "Verify failed: unknown service",
        }

    corpus = "\n".join(state.get("evidence", []))
    markers = scenario.verify_markers
    missing = [m for m in markers if m not in corpus]

    if not missing:
        cause = (
            f"Confirmed {scenario.alert_type} for {service}: "
            f"logs/status match {', '.join(markers)}"
        )
        return {
            "verified": True,
            "root_cause": cause,
            "status_message": "Root cause verified",
            "evidence": [f"[verify] {cause}"],
        }

    new_retries = retries + 1
    return {
        "verified": False,
        "verify_retries": new_retries,
        "status_message": (
            f"Insufficient evidence (missing {missing}); retry {new_retries}/2"
        ),
        "evidence": [f"[verify] missing markers: {missing}"],
    }


def approval_prepare_node(state: TriageState) -> dict:
    return {
        "approval": "pending",
        "status_message": "Awaiting human approval in Discord",
    }


def execute_node(state: TriageState) -> dict:
    if state.get("approval") != "approved":
        return {
            "status_message": "Execution skipped: not approved",
        }

    service = state["service"]
    calls: list[dict] = []
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    restart = tools.restart_deployment(service)
    calls.append(tools.record_tool_call("restart_deployment", {"service": service}, restart))

    md = f"""# Post-mortem: {service}

**Generated:** {now}  
**Alert type:** {state.get("alert_type")}  
**Root cause:** {state.get("root_cause")}

## Timeline
- Triage classified incident as **{state.get("alert_type")}**
- Evidence gathered in **{state.get("gather_round", 0)}** round(s)
- Human approved remediation via Discord

## Evidence summary
{chr(10).join('- ' + e[:200].replace(chr(10), ' ') for e in state.get("evidence", [])[-6:])}

## Remediation
```json
{restart}
```

## Follow-ups
- [ ] Monitor error budget and pod restarts for 24h
- [ ] Add alert threshold if this was a near-miss
"""
    filename = f"{service}-{now.replace(':', '').replace('-', '')}.md"
    saved = tools.save_postmortem(filename, md)
    calls.append(
        tools.record_tool_call(
            "save_postmortem", {"filename": filename, "markdown": "..."}, saved
        )
    )

    return {
        "remediation_result": restart,
        "postmortem_path": saved.get("path", ""),
        "postmortem_markdown": md,
        "status_message": "Remediation executed and post-mortem saved",
        "mcp_tool_calls": calls,
    }