# KubeTriage Agent

Self-hosted, multi-step **Kubernetes incident triage** agent built with **LangGraph**, **FastMCP**, and **Discord**.  
Trigger `/triage <service>` in Discord to run a bounded investigation loop, pause for **human-in-the-loop approval**, then remediate and write a Markdown post-mortem.

```text
[Discord: /triage checkout-api]
              │
              ▼
    ┌───────────────────┐
    │   1. Triage Node  │  Classify alert (OOMKilled, ImagePull, DB Pool, DNS, CrashLoop)
    └─────────┬─────────┘
              ▼
    ┌───────────────────┐
    │   2. Gather Node  │  MCP read-only: pod status, logs, runbook
    └─────────┬─────────┘
              ▼
    ┌───────────────────┐   Insufficient evidence (max 2 retries)
    │   3. Verify Node  │──────────────────────────────────────┐
    └─────────┬─────────┘                                      │
              │ Root cause confirmed                           ▼
              ▼                                      [Loop back to Gather]
    ┌───────────────────┐
    │  4. Approval Gate │  Discord embed + [Approve] [Reject]
    └─────────┬─────────┘
              │ Approved
              ▼
    ┌───────────────────┐
    │  5. Execute Node  │  restart_deployment + save_postmortem
    └───────────────────┘
```

## Demo services

| Service | Alert type |
|---------|------------|
| `checkout-api` | OOMKilled |
| `catalog-worker` | ImagePull |
| `order-db-proxy` | DB Pool |
| `search-api` | DNS |
| `auth-gateway` | CrashLoop |

## Quick start

### 1. Install

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
```

### 2. (Optional) Run FastMCP server

The LangGraph nodes call the same mock backend as MCP tools. For a standalone MCP process (e.g. Cursor / Claude Desktop):

```bash
export POSTMORTEM_DIR=./postmortems
python -m kubetriage.mcp_server
# or: fastmcp run kubetriage.mcp_server:mcp
```

**Read-only tools:** `get_pod_status`, `get_pod_logs`, `get_runbook`, `list_known_services`  
**Write tools (post-approval):** `restart_deployment`, `save_postmortem`

### 3. Run Discord bot

1. Create a [Discord application](https://discord.com/developers/applications), add a Bot, copy the token.
2. Enable **Message Content** if needed; for slash commands only, default intents are enough.
3. Invite the bot with `applications.commands` scope.
4. Set `DISCORD_BOT_TOKEN` and optionally `DISCORD_GUILD_ID` (faster command sync while developing).

```bash
kubetriage-discord
```

In Discord: `/triage service:checkout-api` → review the embed → **Approve** or **Reject**.

### 4. Optional LLM enrichment

Set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`) to refine the one-line root-cause summary during triage. The workflow runs fully without an API key using deterministic mock data.

## Development

```bash
pytest
```

## Project layout

| Path | Role |
|------|------|
| `src/kubetriage/graph.py` | LangGraph workflow and interrupt/resume |
| `src/kubetriage/nodes.py` | Triage, gather, verify, execute nodes |
| `src/kubetriage/mcp_server.py` | FastMCP tool server |
| `src/kubetriage/mock_k8s.py` | Mock cluster scenarios |
| `src/kubetriage/discord_bot.py` | Slash command + approval UI |

## License

MIT