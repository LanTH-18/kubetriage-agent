"""Discord bot: /triage command and approval buttons."""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from typing import Any

import discord
from discord import app_commands
from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver

from kubetriage import mock_k8s
from kubetriage.graph import build_graph, resume_after_approval, run_until_pause

load_dotenv()

log = logging.getLogger(__name__)

CHECKPOINTER = MemorySaver()
GRAPH = build_graph(checkpointer=CHECKPOINTER)

# thread_id -> discord message id (for logging)
_PENDING: dict[str, int] = {}


class ApprovalView(discord.ui.View):
    def __init__(self, thread_id: str, timeout: float = 3600) -> None:
        super().__init__(timeout=timeout)
        self.thread_id = thread_id

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success)
    async def approve(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._finish(interaction, approved=True)

    @discord.ui.button(label="Reject", style=discord.ButtonStyle.danger)
    async def reject(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._finish(interaction, approved=False)

    async def _finish(self, interaction: discord.Interaction, *, approved: bool) -> None:
        for child in self.children:
            if isinstance(child, discord.ui.Button):
                child.disabled = True

        await interaction.response.defer(thinking=True)
        try:
            final = await asyncio.to_thread(
                resume_after_approval,
                self.thread_id,
                approved,
                GRAPH,
                checkpointer=CHECKPOINTER,
            )
        except Exception as exc:
            log.exception("resume failed")
            await interaction.followup.send(f"Resume failed: {exc}", ephemeral=True)
            return

        await interaction.edit_original_response(view=self)
        if approved:
            text = (
                f"**Approved** — remediation complete.\n"
                f"Status: {final.get('status_message')}\n"
                f"Post-mortem: `{final.get('postmortem_path', 'n/a')}`"
            )
        else:
            text = f"**Rejected** — no changes applied.\n{final.get('status_message', '')}"
        await interaction.followup.send(text)


def _embed_for_interrupt(service: str, state: dict[str, Any], interrupt_payload: Any) -> discord.Embed:
    payload = interrupt_payload if isinstance(interrupt_payload, dict) else {}
    embed = discord.Embed(
        title=f"KubeTriage — {service}",
        description="Review findings and approve remediation.",
        color=discord.Color.orange(),
    )
    embed.add_field(name="Alert type", value=str(state.get("alert_type", payload.get("alert_type"))), inline=True)
    embed.add_field(name="Gather rounds", value=str(state.get("gather_round", "?")), inline=True)
    embed.add_field(name="Root cause", value=str(state.get("root_cause", payload.get("root_cause")))[:1024])
    evidence = state.get("evidence") or payload.get("evidence") or []
    if evidence:
        excerpt = "\n".join(str(e)[:300] for e in evidence[-3:])
        embed.add_field(name="Evidence (latest)", value=excerpt[:1024], inline=False)
    embed.set_footer(text="Human-in-the-loop approval required")
    return embed


class TriageBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        guild_id = os.getenv("DISCORD_GUILD_ID")
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        log.info("Slash commands synced")

    async def on_ready(self) -> None:
        log.info("Logged in as %s", self.user)


bot = TriageBot()


@bot.tree.command(name="triage", description="Run Kubernetes incident triage for a service")
@app_commands.describe(service="Service name (e.g. checkout-api)")
async def triage_cmd(interaction: discord.Interaction, service: str) -> None:
    service = service.strip()
    await interaction.response.defer(thinking=True)

    thread_id = str(uuid.uuid4())
    try:
        state, interrupt_payload = await asyncio.to_thread(
            run_until_pause, service, thread_id, GRAPH, checkpointer=CHECKPOINTER
        )
    except Exception as exc:
        log.exception("triage run failed")
        await interaction.followup.send(f"Triage failed: {exc}")
        return

    if interrupt_payload is not None and state.get("verified"):
        embed = _embed_for_interrupt(service, state, interrupt_payload)
        view = ApprovalView(thread_id=thread_id)
        msg = await interaction.followup.send(embed=embed, view=view)
        _PENDING[thread_id] = msg.id
        return

    status = state.get("status_message", "Triage finished")
    if state.get("approval") == "rejected" and not state.get("verified"):
        known = ", ".join(mock_k8s.list_services())
        await interaction.followup.send(
            f"{status}\nKnown demo services: {known}"
        )
    else:
        await interaction.followup.send(status)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        raise SystemExit("Set DISCORD_BOT_TOKEN in .env")
    bot.run(token)


if __name__ == "__main__":
    main()