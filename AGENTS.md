# Agentic project guide

This repository is an **agentic** incident-triage system. Use this file when extending behavior with AI coding agents.

## Goals

- Multi-step **LangGraph** workflow with explicit state (`src/kubetriage/state.py`).
- **FastMCP** exposes the same mock Kubernetes tools as the graph (`mcp_server.py` ↔ `tools.py` / `mock_k8s.py`).
- **Discord** is the human control plane: slash command in, approval buttons before any write.

## Safe change boundaries

- Do **not** call `restart_deployment` or `save_postmortem` from triage/gather/verify nodes.
- Keep **max 2 verify retries** unless product requirements change (`graph.py` → `MAX_VERIFY_RETRIES`).
- Approval must stay on `interrupt()` in `approval_gate_node`; resume via `Command(resume=...)`.
- New demo services belong in `mock_k8s.SCENARIOS` with `verify_markers` and a matching `RUNBOOKS` entry.

## Local verification

```bash
pip install -e ".[dev]"
pytest
# Discord (needs DISCORD_BOT_TOKEN):
kubetriage-discord
```

## Environment

See `.env.example`. Never commit `.env` or tokens.