"""Tool facade shared by LangGraph nodes and FastMCP (mock K8s backend)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from kubetriage import mock_k8s


def get_pod_status(service: str) -> dict:
    return mock_k8s.pod_status_payload(service)


def get_pod_logs(service: str, tail_lines: int = 50) -> dict:
    return mock_k8s.pod_logs_payload(service, tail_lines=tail_lines)


def get_runbook(alert_type: str) -> dict:
    return mock_k8s.runbook_payload(alert_type)


def restart_deployment(service: str) -> dict:
    return mock_k8s.restart_deployment(service)


def save_postmortem(filename: str, markdown: str) -> dict:
    postmortem_dir = Path(os.environ.get("POSTMORTEM_DIR", "./postmortems"))
    postmortem_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    if not safe_name.endswith(".md"):
        safe_name += ".md"
    path = postmortem_dir / safe_name
    path.write_text(markdown, encoding="utf-8")
    result = mock_k8s.save_postmortem(str(path), markdown)
    result["path"] = str(path.resolve())
    return result


def record_tool_call(name: str, args: dict, result: dict) -> dict:
    return {"tool": name, "args": args, "result_preview": json.dumps(result)[:500]}