"""Mock Kubernetes data for demo triage scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ALERT_TYPES = (
    "OOMKilled",
    "ImagePull",
    "DB Pool",
    "DNS",
    "CrashLoop",
)


@dataclass(frozen=True)
class ServiceScenario:
    service: str
    namespace: str
    alert_type: str
    pod_name: str
    phase: str
    container_status: str
    last_exit_reason: str
    log_snippet: str
    verify_markers: tuple[str, ...]


SCENARIOS: dict[str, ServiceScenario] = {
    "checkout-api": ServiceScenario(
        service="checkout-api",
        namespace="payments",
        alert_type="OOMKilled",
        pod_name="checkout-api-7f9c8d6b4-xk2jp",
        phase="Running",
        container_status="Waiting",
        last_exit_reason="OOMKilled",
        log_snippet=(
            "java.lang.OutOfMemoryError: Java heap space\n"
            "	at com.acme.checkout.CartService.buildCart(CartService.java:142)\n"
            "Killed\n"
        ),
        verify_markers=("OutOfMemoryError", "OOMKilled"),
    ),
    "catalog-worker": ServiceScenario(
        service="catalog-worker",
        namespace="catalog",
        alert_type="ImagePull",
        pod_name="catalog-worker-5d8f7c9-abc12",
        phase="Pending",
        container_status="Waiting",
        last_exit_reason="ErrImagePull",
        log_snippet=(
            "Failed to pull image \"registry.internal/catalog-worker:broken-tag\": "
            "manifest unknown\n"
        ),
        verify_markers=("ErrImagePull", "manifest unknown"),
    ),
    "order-db-proxy": ServiceScenario(
        service="order-db-proxy",
        namespace="data",
        alert_type="DB Pool",
        pod_name="order-db-proxy-6c4b8d-zz99",
        phase="Running",
        container_status="Running",
        last_exit_reason="",
        log_snippet=(
            "ERROR pool exhausted: timeout waiting for connection after 30000ms\n"
            "HikariPool-1 - Connection is not available, request timed out\n"
        ),
        verify_markers=("pool exhausted", "HikariPool"),
    ),
    "search-api": ServiceScenario(
        service="search-api",
        namespace="search",
        alert_type="DNS",
        pod_name="search-api-9a2b3c-def45",
        phase="Running",
        container_status="Running",
        last_exit_reason="",
        log_snippet=(
            "java.net.UnknownHostException: elasticsearch.search.svc.cluster.local\n"
            "failed to resolve upstream host\n"
        ),
        verify_markers=("UnknownHostException", "elasticsearch.search"),
    ),
    "auth-gateway": ServiceScenario(
        service="auth-gateway",
        namespace="edge",
        alert_type="CrashLoop",
        pod_name="auth-gateway-4e7f1a-ghi67",
        phase="Running",
        container_status="Waiting",
        last_exit_reason="Error",
        log_snippet=(
            "panic: invalid JWT signing key configuration\n"
            "goroutine 1 [running]:\n"
            "main.main()\n"
        ),
        verify_markers=("panic:", "JWT signing key"),
    ),
}

RUNBOOKS: dict[str, str] = {
    "OOMKilled": """# Runbook: OOMKilled
1. Confirm heap/dump settings and recent deploy.
2. Check memory limits vs requests in deployment manifest.
3. Scale replicas temporarily; plan memory limit bump or leak fix.
4. Remediation: rolling restart after limit increase (mock: restart deployment).
""",
    "ImagePull": """# Runbook: ImagePull / ErrImagePull
1. Verify image tag exists in registry.
2. Check imagePullSecrets and registry credentials.
3. Roll back to last known good tag if tag is bad.
4. Remediation: fix tag and restart deployment.
""",
    "DB Pool": """# Runbook: DB connection pool exhaustion
1. Check DB max connections and app pool size.
2. Look for slow queries or connection leaks in logs.
3. Reduce pool size or scale DB; restart app to clear stuck connections.
4. Remediation: restart deployment after pool config review.
""",
    "DNS": """# Runbook: DNS resolution failures
1. Verify Service and Endpoints for upstream hostname.
2. Check CoreDNS logs and NetworkPolicy.
3. Confirm FQDN matches cluster DNS suffix.
4. Remediation: fix Service/name; restart dependent pods if needed.
""",
    "CrashLoop": """# Runbook: CrashLoopBackOff
1. Read container exit code and last logs.
2. Compare config/secrets with last healthy release.
3. Roll back or fix config; then restart.
4. Remediation: restart after config fix (mock: restart deployment).
""",
}

# In-memory remediation audit trail
_restart_log: list[dict[str, Any]] = []


def list_services() -> list[str]:
    return sorted(SCENARIOS.keys())


def get_scenario(service: str) -> ServiceScenario | None:
    return SCENARIOS.get(service)


def pod_status_payload(service: str) -> dict[str, Any]:
    s = SCENARIOS.get(service)
    if not s:
        return {
            "found": False,
            "service": service,
            "message": f"No pods found for service {service!r}. Known: {list_services()}",
        }
    return {
        "found": True,
        "service": s.service,
        "namespace": s.namespace,
        "pod": s.pod_name,
        "phase": s.phase,
        "container_status": s.container_status,
        "last_exit_reason": s.last_exit_reason,
        "alert_type_hint": s.alert_type,
    }


def pod_logs_payload(service: str, tail_lines: int = 50) -> dict[str, Any]:
    s = SCENARIOS.get(service)
    if not s:
        return {"found": False, "service": service, "logs": ""}
    lines = s.log_snippet.strip().split("\n")
    return {
        "found": True,
        "service": s.service,
        "pod": s.pod_name,
        "tail_lines": tail_lines,
        "logs": "\n".join(lines[-tail_lines:]),
    }


def runbook_payload(alert_type: str) -> dict[str, Any]:
    body = RUNBOOKS.get(alert_type)
    if not body:
        return {
            "found": False,
            "alert_type": alert_type,
            "available": list(RUNBOOKS.keys()),
        }
    return {"found": True, "alert_type": alert_type, "markdown": body}


def restart_deployment(service: str) -> dict[str, Any]:
    s = SCENARIOS.get(service)
    if not s:
        return {"ok": False, "service": service, "message": "unknown service"}
    entry = {
        "service": service,
        "namespace": s.namespace,
        "action": "rollout restart deployment/" + service,
        "status": "succeeded",
    }
    _restart_log.append(entry)
    return {"ok": True, **entry}


def save_postmortem(filename: str, markdown: str) -> dict[str, Any]:
    return {
        "ok": True,
        "filename": filename,
        "bytes": len(markdown.encode("utf-8")),
    }


def restart_history() -> list[dict[str, Any]]:
    return list(_restart_log)