
#!/usr/bin/env python3

import argparse
import datetime
import fcntl
import json
import logging
import os
import sqlite3

from pathlib import Path

from report import (
    STORAGE_ROOT,
    WEBHOOK_URL,
    COLLEGE_NAME,
    send_discord,
)


# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────

ALERT_THRESHOLD = int(
    os.environ.get("MAIL_ALERT_THRESHOLD", "10")
)

STATE_DIR = Path("/var/lib/mail-monitor")

STATE_DB = STATE_DIR / "alerts.sqlite"

LOCK_FILE = STATE_DIR / "monitor.lock"

ALERT_RETENTION_DAYS = 30


# ─────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

logger = logging.getLogger("mail_monitor")


# ─────────────────────────────────────────────
# Read existing MIAB daily email counters
# ─────────────────────────────────────────────

def get_daily_email_counts(exceeded_only=True):

    today = datetime.date.today().isoformat()

    db_path = (
        STORAGE_ROOT / "mail" / "users.sqlite"
    )

    conn = sqlite3.connect(
        db_path.as_uri() + "?mode=ro",
        uri=True,
        timeout=10,
    )

    try:

        conn.row_factory = sqlite3.Row

        rows = conn.execute(
            """
            SELECT
                email,
                daily_limit,

                CASE
                    WHEN last_reset = ?
                    THEN COALESCE(emails_sent, 0)
                    ELSE 0
                END AS emails_sent,

                last_reset

            FROM users

            ORDER BY emails_sent DESC, email ASC
            """,
            (today,),
        ).fetchall()

        users = [dict(row) for row in rows]

        if exceeded_only:

            users = [
                user
                for user in users
                if user["emails_sent"] > ALERT_THRESHOLD
            ]

        return users

    finally:

        conn.close()


# ─────────────────────────────────────────────
# Initialize alert state database
# ─────────────────────────────────────────────

def initialize_state_db(conn):

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sent_alerts (

            email TEXT NOT NULL,

            alert_date TEXT NOT NULL,

            email_count INTEGER NOT NULL,

            PRIMARY KEY (email, alert_date)

        )
        """
    )

    conn.commit()


# ─────────────────────────────────────────────
# Check if notification was already sent
# ─────────────────────────────────────────────

def already_notified(conn, email, alert_date):

    row = conn.execute(
        """
        SELECT 1
        FROM sent_alerts
        WHERE email = ?
          AND alert_date = ?
        """,
        (email, alert_date),
    ).fetchone()

    return row is not None


# ─────────────────────────────────────────────
# Save successful notification
# ─────────────────────────────────────────────

def save_notification(
    conn,
    email,
    alert_date,
    email_count,
):

    conn.execute(
        """
        INSERT INTO sent_alerts (
            email,
            alert_date,
            email_count
        )
        VALUES (?, ?, ?)
        """,
        (
            email,
            alert_date,
            email_count,
        ),
    )

    conn.commit()


# ─────────────────────────────────────────────
# Remove old notification history
# ─────────────────────────────────────────────

def cleanup_old_alerts(conn):

    cutoff = (
        datetime.date.today()
        - datetime.timedelta(
            days=ALERT_RETENTION_DAYS
        )
    ).isoformat()

    conn.execute(
        """
        DELETE FROM sent_alerts
        WHERE alert_date < ?
        """,
        (cutoff,),
    )

    conn.commit()


# ─────────────────────────────────────────────
# Create Discord alert
# ─────────────────────────────────────────────

def create_email_alert(user):

    email = user["email"]

    count = user["emails_sent"]

    daily_limit = user["daily_limit"]

    alert_date = user["last_reset"]

    hard_limit = (
        "Unlimited"
        if daily_limit == 0
        else str(daily_limit)
    )

    return {

        "username": f"{COLLEGE_NAME} Mail Server",

        "allowed_mentions": {
            "parse": []
        },

        "embeds": [
            {
                "title": (
                    f"🚨 {COLLEGE_NAME} "
                    "Daily Email Threshold Exceeded"
                ),

                "description": (
                    "An authenticated email account has "
                    "exceeded the daily monitoring threshold."
                ),

                "color": 15158332,

                "fields": [

                    {
                        "name": "👤 Email Account",
                        "value": email,
                        "inline": False,
                    },

                    {
                        "name": "✉️ Emails Counted Today",
                        "value": str(count),
                        "inline": True,
                    },

                    {
                        "name": "⚠️ Alert Threshold",
                        "value": str(ALERT_THRESHOLD),
                        "inline": True,
                    },

                    {
                        "name": "📧 Daily Sending Limit",
                        "value": hard_limit,
                        "inline": True,
                    },

                    {
                        "name": "📅 Date",
                        "value": alert_date,
                        "inline": True,
                    },

                    {
                        "name": "🔍 Recommended Action",
                        "value": (
                            "Review the account's recent "
                            "outgoing email activity."
                        ),
                        "inline": False,
                    },

                ],

                "footer": {
                    "text": (
                        f"{COLLEGE_NAME} "
                        "Mail Server Monitoring"
                    )
                },

                "timestamp": datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat(),

            }
        ],
    }


# ─────────────────────────────────────────────
# Check daily email thresholds
# ─────────────────────────────────────────────

def check_daily_alerts():

    if not WEBHOOK_URL:

        raise RuntimeError(
            "DISCORD_WEBHOOK_URL is not configured"
        )

    STATE_DIR.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700,
    )

    with open(LOCK_FILE, "a") as lock:

        # Prevent overlapping executions.

        try:

            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB,
            )

        except BlockingIOError:

            logger.info(
                "Another monitoring process is running."
            )

            return

        # Read existing daily quota counters.

        users = get_daily_email_counts(
            exceeded_only=True
        )

        conn = sqlite3.connect(
            STATE_DB,
            timeout=10,
        )

        alerts_sent = 0
        alerts_skipped = 0
        failures = 0

        try:

            initialize_state_db(conn)

            for user in users:

                email = user["email"]

                count = user["emails_sent"]

                alert_date = user["last_reset"]

                # Send only one alert per account per day.

                if already_notified(
                    conn,
                    email,
                    alert_date,
                ):

                    alerts_skipped += 1

                    continue

                try:

                    payload = create_email_alert(user)

                    send_discord(payload)

                except Exception as exc:

                    # Avoid logging the secret webhook URL.

                    logger.error(
                        "Discord alert failed: "
                        "user=%s error_type=%s",
                        email,
                        type(exc).__name__,
                    )

                    failures += 1

                    # Retry during the next timer execution.

                    continue

                # Record only successful notifications.

                save_notification(
                    conn,
                    email,
                    alert_date,
                    count,
                )

                alerts_sent += 1

                logger.info(
                    "QUOTA_ALERT_SENT user=%s count=%d",
                    email,
                    count,
                )

            cleanup_old_alerts(conn)

        finally:

            conn.close()

        logger.info(
            "Monitoring completed: "
            "exceeded=%d sent=%d skipped=%d failed=%d",
            len(users),
            alerts_sent,
            alerts_skipped,
            failures,
        )

        if failures:

            raise RuntimeError(
                f"{failures} Discord notification(s) failed"
            )


# ─────────────────────────────────────────────
# Command-line interface
# ─────────────────────────────────────────────

def main():

    parser = argparse.ArgumentParser(
        description="MIAB Mail Server Activity Monitor"
    )

    group = parser.add_mutually_exclusive_group()

    group.add_argument(
        "--check-alerts",
        action="store_true",
        help="Check daily email sending thresholds",
    )

    group.add_argument(
        "--daily-counts",
        action="store_true",
        help="Display accounts exceeding the threshold",
    )

    group.add_argument(
        "--all-counts",
        action="store_true",
        help="Display daily email counts for all accounts",
    )

    args = parser.parse_args()

    if ALERT_THRESHOLD < 0:

        parser.error(
            "MAIL_ALERT_THRESHOLD cannot be negative"
        )

    if args.daily_counts:

        print(
            json.dumps(
                get_daily_email_counts(
                    exceeded_only=True
                ),
                indent=2,
            )
        )

        return

    if args.all_counts:

        print(
            json.dumps(
                get_daily_email_counts(
                    exceeded_only=False
                ),
                indent=2,
            )
        )

        return

    check_daily_alerts()


if __name__ == "__main__":

    main()
