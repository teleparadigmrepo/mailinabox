#!/usr/bin/env python3

import asyncio
import logging
import os

import discord
from discord import app_commands

import report
import monitor

import re

COLLEGE_NAME = report.COLLEGE_NAME

COLLEGE_PREFIX = re.sub(
    r"[^a-z0-9-]",
    "-",
    COLLEGE_NAME.strip().lower()
).strip("-")

TOKEN = os.environ["DISCORD_BOT_TOKEN"]

GUILD_ID = int(
    os.environ["DISCORD_GUILD_ID"]
)

CHANNEL_ID = int(
    os.environ["DISCORD_CHANNEL_ID"]
)

DEFAULT_DAYS = int(
    os.environ.get("REPORT_DAYS", "7")
)


ALLOWED_USERS = {
    int(x.strip())
    for x in os.environ.get(
        "DISCORD_ALLOWED_USER_IDS",
        ""
    ).split(",")
    if x.strip()
}


GUILD = discord.Object(id=GUILD_ID)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

logger = logging.getLogger("mail-report-bot")


class MailBot(discord.Client):

    def __init__(self):
        super().__init__(
            intents=discord.Intents.none()
        )

        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        commands = await self.tree.sync(
            guild=GUILD
        )

        logger.info(
            "Registered %d slash commands",
            len(commands)
        )


client = MailBot()


async def authorized(
    interaction: discord.Interaction
):
    if interaction.guild_id != GUILD_ID:
        await interaction.response.send_message(
            "⛔ This command cannot be used here.",
            ephemeral=True,
        )
        return False

    if interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message(
            "⛔ Use this command in the mail reports channel.",
            ephemeral=True,
        )
        return False

    if (
        ALLOWED_USERS
        and interaction.user.id not in ALLOWED_USERS
    ):
        await interaction.response.send_message(
            "⛔ You are not authorized to request reports.",
            ephemeral=True,
        )
        return False

    return True


async def send_report(
    interaction: discord.Interaction,
    days: int,
):
    if not await authorized(interaction):
        return

    if not 1 <= days <= 30:
        await interaction.response.send_message(
            "Report period must be between 1 and 30 days.",
            ephemeral=True,
        )
        return

    # Tell Discord immediately that we're working.
    await interaction.response.defer(
        thinking=True
    )

    try:
        # report.py scans logs/files and is blocking,
        # so do it outside Discord's event loop.
        payload = await asyncio.to_thread(
            report.create_report,
            days
        )

        embeds = [
            discord.Embed.from_dict(item)
            for item in payload["embeds"]
        ]

        await interaction.followup.send(
            content=(
                f"📊 **Mail Server Report · "
                f"Last {days} day"
                f"{'s' if days != 1 else ''}**"
            ),
            embeds=embeds,
            allowed_mentions=discord.AllowedMentions.none(),
        )

        logger.info(
            "Report requested: user=%s days=%d",
            interaction.user.id,
            days,
        )

    except Exception:
        logger.exception(
            "Report generation failed"
        )

        await interaction.followup.send(
            "❌ Report generation failed. Check the server logs.",
            ephemeral=True,
        )


@client.tree.command(
    name=f"{COLLEGE_PREFIX}-now",
    description=f"Generate {COLLEGE_NAME} mail server report",
    guild=GUILD,
)
async def now(
    interaction: discord.Interaction
):
    await send_report(
        interaction,
        DEFAULT_DAYS
    )


@client.tree.command(
    name=f"{COLLEGE_PREFIX}-last2",
    description=f"Generate {COLLEGE_NAME} last 2 days report",
    guild=GUILD,
)
async def last2(
    interaction: discord.Interaction
):
    await send_report(
        interaction,
        2
    )


@client.tree.command(
    name=f"{COLLEGE_PREFIX}-report",
    description=f"Generate {COLLEGE_NAME} custom report",
    guild=GUILD,
)
@app_commands.describe(
    days="Report period from 1 to 30 days"
)
async def custom_report(
    interaction: discord.Interaction,
    days: app_commands.Range[int, 1, 30],
):
    await send_report(
        interaction,
        days
    )


@client.tree.command(
    name=f"{COLLEGE_PREFIX}-alerts",
    description=f"Show {COLLEGE_NAME} email alert details",
    guild=GUILD,
)
async def alerts(interaction: discord.Interaction):

    if not await authorized(interaction):
        return

    await interaction.response.defer(
        thinking=True,
        ephemeral=True
    )

    try:

        users = await asyncio.to_thread(
            monitor.get_daily_email_counts
        )

        if not users:

            await interaction.followup.send(
                "✅ No accounts have exceeded "
                "the daily threshold.",
                ephemeral=True
            )

            return

        embed = discord.Embed(
            title="🚨 Daily Email Threshold Report",
            color=discord.Color.orange()
        )

        for user in users[:25]:

            embed.add_field(
                name=user["email"],
                value=(
                    f"Emails counted: {user['emails_sent']}\n"
                    f"Daily limit: {user['daily_limit']}"
                ),
                inline=False
            )

        if len(users) > 25:
            embed.set_footer(
                text=f"Showing 25 of {len(users)} accounts"
            )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none()
        )

    except Exception:

        logger.exception("Quota report failed")

        await interaction.followup.send(
            "❌ Unable to retrieve quota details.",
            ephemeral=True
        )


@client.tree.command(
    name=f"{COLLEGE_PREFIX}-queue",
    description=f"Show {COLLEGE_NAME} mail queue statistics",
    guild=GUILD,
)
async def queue_status(
    interaction: discord.Interaction
):

    # Reuse existing authorization checks.
    if not await authorized(interaction):
        return

    await interaction.response.defer(
        thinking=True,
        ephemeral=True,
    )

    try:

        # Execute blocking Postfix command outside
        # the Discord event loop.

        queue = await asyncio.to_thread(
            report.get_mail_queue_stats
        )

        if not queue["available"]:

            await interaction.followup.send(
                "❌ Unable to retrieve mail queue "
                "statistics. Check server logs.",
                ephemeral=True,
            )

            return

        total = queue["total"]

        deferred = queue["deferred"]

        # Determine current queue status.

        if total == 0:

            status = "✅ Mail queue is empty"

            color = discord.Color.green()

        elif deferred > 0:

            status = (
                "⚠️ Deferred messages present"
            )

            color = discord.Color.orange()

        else:

            status = (
                "✅ No deferred messages"
            )

            color = discord.Color.blue()

        # Format oldest message age.

        age = queue["oldest_age_minutes"]

        if total == 0:

            oldest = "N/A"

        elif age >= 1440:

            days, remainder = divmod(age, 1440)

            hours = remainder // 60

            oldest = f"{days}d {hours}h"

        elif age >= 60:

            hours, minutes = divmod(age, 60)

            oldest = f"{hours}h {minutes}m"

        else:

            oldest = f"{age} minutes"

        # Create Discord embed.

        embed = discord.Embed(
            title=(
                f"📨 {report.COLLEGE_NAME} "
                "Mail Queue Status"
            ),
            description=(
                f"{status}\n\n"
                "Current Postfix queue statistics"
            ),
            color=color,
            timestamp=discord.utils.utcnow(),
        )

        embed.add_field(
            name="📨 Total Queued",
            value=str(total),
            inline=True,
        )

        embed.add_field(
            name="🟢 Active",
            value=str(queue["active"]),
            inline=True,
        )

        embed.add_field(
            name="🟠 Deferred",
            value=str(deferred),
            inline=True,
        )

        embed.add_field(
            name="📥 Incoming",
            value=str(queue["incoming"]),
            inline=True,
        )

        embed.add_field(
            name="⏸️ Hold",
            value=str(queue["hold"]),
            inline=True,
        )

        embed.add_field(
            name="📦 Other",
            value=str(
                queue["maildrop"]
                + queue["other"]
            ),
            inline=True,
        )

        embed.add_field(
            name="👥 Pending Recipients",
            value=str(
                queue["pending_recipients"]
            ),
            inline=True,
        )

        embed.add_field(
            name="💾 Total Message Size",
            value=report.human_bytes(
                queue["total_size"]
            ),
            inline=True,
        )

        embed.add_field(
            name="⏳ Oldest Queued Message",
            value=oldest,
            inline=True,
        )

        embed.set_footer(
            text=(
                f"{report.COLLEGE_NAME} "
                "Mail Server Monitoring"
            )
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
            allowed_mentions=(
                discord.AllowedMentions.none()
            ),
        )

        logger.info(
            "Queue report requested: "
            "user=%s total=%d deferred=%d",
            interaction.user.id,
            total,
            deferred,
        )

    except Exception:

        logger.exception(
            "Queue report generation failed"
        )

        await interaction.followup.send(
            "❌ Queue report generation failed. "
            "Check the server logs.",
            ephemeral=True,
        )


@client.event
async def on_ready():
    logger.info(
        "Discord bot connected as %s (%s)",
        client.user,
        client.user.id,
    )


client.run(
    TOKEN,
    log_handler=None,
)