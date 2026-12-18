"""LangGraph state for KubeTriage."""

from __future__ import annotations

import operator
from typing import Annotated, Any, Literal

from typing_extensions import TypedDict

AlertType = Literal["OOMKilled", "ImagePull", "DB Pool", "DNS", "CrashLoop"]
ApprovalStatus = Literal["pending", "approved", "rejected"]


class TriageState(TypedDict, total=False):
    service: str
    thread_id: str
    alert_type: AlertType | str
    root_cause: str
    evidence: Annotated[list[str], operator.add]
    gather_round: int
    verify_retries: int
    verified: bool
    approval: ApprovalStatus
    remediation_result: dict[str, Any]
    postmortem_path: str
    postmortem_markdown: str
    status_message: str
    mcp_tool_calls: Annotated[list[dict[str, Any]], operator.add]