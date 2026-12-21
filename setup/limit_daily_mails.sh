#!/bin/bash

set -e

echo "Setting up Daily Mail Sending Limits..."

# Load Mail-in-a-Box configuration.
source /etc/mailinabox.conf

# Configuration.
POLICY_DIR="/opt/mail-policies"
POLICY_FILE="$POLICY_DIR/sender_daily_limit_policy.py"
LOG_FILE="/var/log/sender_daily_limit_policy.log"

echo "Creating policy directory..."

install -d -o root -g root -m 755 "$POLICY_DIR"

echo "Configuring log file..."

touch "$LOG_FILE"
chown www-data:adm "$LOG_FILE"
chmod 640 "$LOG_FILE"

echo "Installing sender daily limit policy..."

cat > "$POLICY_FILE" <<'PYTHON'
#!/usr/bin/env python3

import sys
import sqlite3
import logging

from pathlib import Path
from datetime import datetime


# --------------------------------------------------
# Configuration
# --------------------------------------------------

STORAGE_ROOT = sys.argv[1] if len(sys.argv) > 1 else "/home/user-data"

DB_PATH = Path(STORAGE_ROOT) / "mail" / "users.sqlite"

LOG_PATH = "/var/log/sender_daily_limit_policy.log"

TEMPORARY_ERROR = (
    "451 4.3.0 Sending mail temporarily unavailable"
)

DAILY_LIMIT_EXCEEDED = (
    "550 5.7.1 Daily sending limit exceeded"
)


# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    filename=LOG_PATH,
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

logger = logging.getLogger("sender_daily_limit_policy")


# --------------------------------------------------
# Daily limit enforcement
# --------------------------------------------------

def enforce_daily_limit(username, recipient_count):

    conn = None

    try:

        # Open existing database.
        # mode=rw prevents accidental database creation.
        conn = sqlite3.connect(
            DB_PATH.as_uri() + "?mode=rw",
            uri=True,
            timeout=5
        )

        # Acquire the database write transaction before
        # reading the current counter.
        conn.execute("BEGIN IMMEDIATE")

        today = datetime.now().strftime("%Y-%m-%d")

        row = conn.execute(
            """
            SELECT
                daily_limit,
                emails_sent,
                last_reset
            FROM users
            WHERE email = ?
            """,
            (username,)
        ).fetchone()

        # An authenticated user should have a limit record.
        if row is None:

            conn.rollback()

            logger.warning(
                "USER_NOT_FOUND user=%s",
                username
            )

            return TEMPORARY_ERROR

        limit, sent, last_reset = row

        limit = int(limit)
        sent = int(sent or 0)

        if limit < 0 or sent < 0:
            raise ValueError("Invalid limit configuration")

        # Reset the counter when the date changes.
        if last_reset != today:
            sent = 0

        # Zero means unlimited sending.
        if limit != 0 and sent >= limit:

            conn.rollback()

            logger.warning(
                "DAILY_LIMIT_EXCEEDED "
                "user=%s sent=%d limit=%d",
                username,
                sent,
                limit
            )

            return DAILY_LIMIT_EXCEEDED

        # Increment exactly once for this policy check.
        new_count = sent + 1

        conn.execute(
            """
            UPDATE users
            SET emails_sent = ?,
                last_reset = ?
            WHERE email = ?
            """,
            (new_count, today, username)
        )

        conn.commit()

        logger.info(
            "MESSAGE_ALLOWED user=%s "
            "sent=%d limit=%d recipients=%d",
            username,
            new_count,
            limit,
            recipient_count
        )

        return "DUNNO"

    except Exception:

        if conn is not None:

            try:
                conn.rollback()

            except sqlite3.Error:
                logger.exception("ROLLBACK_FAILED")

        logger.exception(
            "DAILY_LIMIT_POLICY_ERROR user=%s",
            username
        )

        return TEMPORARY_ERROR

    finally:

        if conn is not None:
            conn.close()


# --------------------------------------------------
# Process Postfix policy request
# --------------------------------------------------

def process_request(params):

    protocol_state = params.get(
        "protocol_state", ""
    ).strip().upper()

    # Only process completed SMTP messages.
    if protocol_state != "END-OF-MESSAGE":
        return "DUNNO"

    username = params.get(
        "sasl_username", ""
    ).strip().lower()

    sender = params.get(
        "sender", ""
    ).strip().lower()

    # This policy is intended for authenticated users.
    if not username:
        return "DUNNO"

    recipient_count = int(
        params.get("recipient_count", "0") or 0
    )

    logger.info(
        "POLICY_REQUEST user=%s sender=%s "
        "recipients=%d",
        username,
        sender,
        recipient_count
    )

    return enforce_daily_limit(
        username,
        recipient_count
    )


# --------------------------------------------------
# Persistent Postfix policy protocol
# --------------------------------------------------

def main():

    params = {}

    for line in sys.stdin:

        line = line.rstrip("\r\n")

        # An empty line marks the end of a request.
        if not line:

            if not params:
                continue

            try:

                action = process_request(params)

            except Exception:

                logger.exception(
                    "REQUEST_PROCESSING_ERROR"
                )

                action = TEMPORARY_ERROR

            # Postfix requires an empty line after
            # each policy response.
            print(
                f"action={action}\n",
                flush=True
            )

            # Prepare for the next request.
            params = {}

            continue

        if "=" in line:

            name, value = line.split("=", 1)

            params[name.lower()] = value


# --------------------------------------------------
# Entry point
# --------------------------------------------------

if __name__ == "__main__":
    main()

PYTHON

echo "Setting policy file permissions..."

chown root:root "$POLICY_FILE"
chmod 755 "$POLICY_FILE"

echo "Validating Python syntax..."

python3 -m py_compile "$POLICY_FILE"

echo "Daily Mail Sending Limit setup completed."