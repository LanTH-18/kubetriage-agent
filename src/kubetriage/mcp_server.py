"""FastMCP server exposing mock Kubernetes triage tools."""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastmcp import FastMCP

from kubetriage import mock_k8s

mcp = FastMCP(
    name="KubeTriage MCP",
    instructions=(
        "Read-only tools for incident investigation (pod status, logs, runbooks) "
        "and write tools for remediation (restart_deployment, save_postmortem) "
        "after human approval."
    ),
)


@mcp.tool
def get_pod_status(service: str) -> str:
    """Return mock pod status for a service (read-only)."""
    return json.dumps(mock_k8s.pod_status_payload(service), indent=2)


@mcp.tool
def get_pod_logs(service: str, tail_lines: int = 50) -> str:
    """Return mock container logs for a service (read-only)."""
    return json.dumps(mock_k8s.pod_logs_payload(service, tail_lines=tail_lines), indent=2)


@mcp.tool
def get_runbook(alert_type: str) -> str:
    """Return markdown runbook for an alert type (read-only)."""
    return json.dumps(mock_k8s.runbook_payload(alert_type), indent=2)


@mcp.tool
def list_known_services() -> str:
    """List services with mock incident scenarios."""
    return json.dumps({"services": mock_k8s.list_services()}, indent=2)


@mcp.tool
def restart_deployment(service: str) -> str:
    """Rolling restart for a deployment (write — use only after approval)."""
    return json.dumps(mock_k8s.restart_deployment(service), indent=2)


@mcp.tool
def save_postmortem(filename: str, markdown: str) -> str:
    """Persist a markdown post-mortem to disk (write)."""
    postmortem_dir = Path(os.environ.get("POSTMORTEM_DIR", "./postmortems"))
    postmortem_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(filename).name
    if not safe_name.endswith(".md"):
        safe_name += ".md"
    path = postmortem_dir / safe_name
    path.write_text(markdown, encoding="utf-8")
    result = mock_k8s.save_postmortem(str(path), markdown)
    result["path"] = str(path.resolve())
    return json.dumps(result, indent=2)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()