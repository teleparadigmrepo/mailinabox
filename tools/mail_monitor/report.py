#!/usr/bin/env python3


import datetime
import gzip
import json
import os
import re
import sqlite3
import subprocess
import urllib.request
from pathlib import Path
import argparse




# ─────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────


STORAGE_ROOT = Path(
   os.environ.get("STORAGE_ROOT", "/home/user-data")
)


WEBHOOK_URL = os.environ.get(
   "DISCORD_WEBHOOK_URL",
   ""
)


REPORT_DAYS = int(
   os.environ.get("REPORT_DAYS", "7")
)


TOP_N = int(
   os.environ.get("TOP_N", "5")
)

COLLEGE_NAME = os.environ.get(
    "COLLEGE_NAME",
    "Mail"
).strip()



# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────


def human_bytes(size):
   size = float(size)


   units = ["B", "KB", "MB", "GB", "TB"]


   for unit in units:
       if size < 1024 or unit == units[-1]:
           if size >= 10 or unit == "B":
               return f"{size:.0f} {unit}"
           return f"{size:.1f} {unit}"


       size /= 1024




def fmt_int(value):
   return f"{value:,}"




# ─────────────────────────────────────────────
# Mail-in-a-Box users
# ─────────────────────────────────────────────


def get_users():
   db_path = STORAGE_ROOT / "mail" / "users.sqlite"


   conn = sqlite3.connect(
       f"file:{db_path}?mode=ro",
       uri=True
   )


   try:
       rows = conn.execute(
           "SELECT email FROM users ORDER BY email"
       ).fetchall()


       return [
           row[0]
           for row in rows
       ]


   finally:
       conn.close()




# ─────────────────────────────────────────────
# Mailbox storage
#
# Use Dovecot's maildirsize file instead of
# recursively scanning every individual email.
# ─────────────────────────────────────────────


def mailbox_size(email):
   username, domain = email.rsplit("@", 1)


   mailbox = (
       STORAGE_ROOT
       / "mail"
       / "mailboxes"
       / domain
       / username
   )


   maildirsize = mailbox / "maildirsize"


   try:
       lines = maildirsize.read_text(
           errors="ignore"
       ).splitlines()


       total = 0


       # First line contains quota metadata.
       for line in lines[1:]:
           parts = line.split()


           if not parts:
               continue


           try:
               total += int(parts[0])
           except ValueError:
               pass


       return max(total, 0)


   except OSError:
       return 0




def get_mailbox_stats(users):
   mailboxes = []


   for email in users:
       mailboxes.append({
           "email": email,
           "size": mailbox_size(email),
       })


   mailboxes.sort(
       key=lambda x: x["size"],
       reverse=True
   )


   total = sum(
       x["size"]
       for x in mailboxes
   )


   return total, mailboxes




# ─────────────────────────────────────────────
# Filesystem storage
# ─────────────────────────────────────────────


def get_disk_stats():
   stats = os.statvfs(STORAGE_ROOT)


   total = (
       stats.f_blocks
       * stats.f_frsize
   )


   free = (
       stats.f_bavail
       * stats.f_frsize
   )


   used = total - free


   percent = (
       used / total * 100
       if total
       else 0
   )


   return {
       "total": total,
       "used": used,
       "free": free,
       "percent": percent,
   }




# ─────────────────────────────────────────────
# Memory
# ─────────────────────────────────────────────


def get_memory_stats():
   values = {}


   with open("/proc/meminfo") as f:
       for line in f:
           key, value = line.split(":", 1)


           values[key] = (
               int(value.split()[0])
               * 1024
           )


   total = values["MemTotal"]


   available = values.get(
       "MemAvailable",
       0
   )


   used = total - available


   return {
       "total": total,
       "used": used,
       "available": available,
       "percent": (
           used / total * 100
           if total
           else 0
       ),
   }




# ─────────────────────────────────────────────
# Server uptime/load
# ─────────────────────────────────────────────


def get_uptime_days():
   with open("/proc/uptime") as f:
       seconds = float(
           f.read().split()[0]
       )


   return int(
       seconds / 86400
   )




def get_load():
   return os.getloadavg()[0]




# ─────────────────────────────────────────────
# Service health
# ─────────────────────────────────────────────


def service_active(service):
   result = subprocess.run(
       [
           "systemctl",
           "is-active",
           "--quiet",
           service,
       ],
       stdout=subprocess.DEVNULL,
       stderr=subprocess.DEVNULL,
   )


   return result.returncode == 0




def get_service_health():
   services = [
       "postfix",
       "dovecot",
       "nginx",
   ]


   return {
       service: service_active(service)
       for service in services
   }




# ─────────────────────────────────────────────
# Mail logs
# ─────────────────────────────────────────────


MONTHS = {
   "Jan": 1,
   "Feb": 2,
   "Mar": 3,
   "Apr": 4,
   "May": 5,
   "Jun": 6,
   "Jul": 7,
   "Aug": 8,
   "Sep": 9,
   "Oct": 10,
   "Nov": 11,
   "Dec": 12,
}




def parse_log_date(line):

    now = datetime.datetime.now()

    # ISO-format timestamp.
    try:
        timestamp = datetime.datetime.fromisoformat(
            line.split(maxsplit=1)[0].replace("Z", "+00:00")
        )

        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone().replace(
                tzinfo=None
            )

        return timestamp

    except (ValueError, IndexError):
        pass

    # Traditional rsyslog timestamp.
    match = re.match(
        r"^([A-Z][a-z]{2})\s+"
        r"(\d{1,2})\s+"
        r"(\d{2}):(\d{2}):(\d{2})",
        line,
    )

    if not match:
        return None

    month_name = match.group(1)

    if month_name not in MONTHS:
        return None

    for year in (now.year, now.year - 1):

        try:

            timestamp = datetime.datetime(
                year,
                MONTHS[month_name],
                int(match.group(2)),
                int(match.group(3)),
                int(match.group(4)),
                int(match.group(5)),
            )

        except ValueError:
            continue

        if timestamp <= now + datetime.timedelta(days=1):
            return timestamp

    return None




def iter_log_files():
   log_dir = Path("/var/log")


   files = []


   for path in log_dir.glob("mail.log*"):
       if path.is_file():
           files.append(path)


   return sorted(files)




def open_log(path):
   if path.suffix == ".gz":
       return gzip.open(
           path,
           "rt",
           errors="ignore"
       )


   return open(
       path,
       "r",
       errors="ignore"
   )





def get_mail_stats(days):

    days = int(days)

    if not 1 <= days <= 30:
        raise ValueError("days must be between 1 and 30")

    now = datetime.datetime.now()

    cutoff = now - datetime.timedelta(days=days)

    registered_users = {
        email.lower()
        for email in get_users()
    }

    # ------------------------------------------
    # Statistics
    # ------------------------------------------

    active_users = set()

    authenticated_messages = {}

    queued_messages = {}

    received_queue_ids = set()

    sent_queue_ids = set()

    internal_queue_ids = set()

    external_queue_ids = set()

    failed_queue_ids = set()

    recipient_status = {}

    rejected_events = set()

    parsed_lines = 0

    unparsed_lines = 0

    # ------------------------------------------
    # Compile regular expressions once
    # ------------------------------------------

    login_pattern = re.compile(
        r"(?:imap|pop3)-login:"
        r".*Login:"
        r".*user=<([^>]+)>",
        re.I,
    )

    postfix_pattern = re.compile(
        r"postfix(?:/[\w.-]+)*/"
        r"(?P<service>[\w.-]+)"
        r"\[\d+\]:\s+"
        r"(?P<queue_id>[A-Za-z0-9]+):\s*"
        r"(?P<details>.*)",
        re.I,
    )

    sasl_pattern = re.compile(
        r"\bsasl_username=([^,\s]+)",
        re.I,
    )

    recipient_pattern = re.compile(
        r"\bto=<([^>]*)>",
        re.I,
    )

    status_pattern = re.compile(
        r"\bstatus=(sent|bounced|deferred|expired)\b",
        re.I,
    )

    # ------------------------------------------
    # Read current and rotated mail logs
    # ------------------------------------------

    log_files = iter_log_files()

    if not log_files:
        raise RuntimeError(
            "No mail log files found in /var/log"
        )

    delivery_events = []

    readable_files = 0

    for path in log_files:

        try:
            f = open_log(path)

        except OSError:
            continue

        readable_files += 1

        with f:

            for line in f:

                timestamp = parse_log_date(line)

                if timestamp is None:

                    unparsed_lines += 1
                    continue

                parsed_lines += 1

                in_period = cutoff <= timestamp <= now

                # ----------------------------------
                # Successful IMAP / POP login
                # ----------------------------------

                if in_period:

                    login = login_pattern.search(line)

                    if login:

                        username = (
                            login.group(1)
                            .strip()
                            .lower()
                        )

                        if username in registered_users:
                            active_users.add(username)

                # ----------------------------------
                # Parse Postfix event
                # ----------------------------------

                match = postfix_pattern.search(line)

                if not match:
                    continue

                service = match.group("service").lower()

                queue_id = match.group("queue_id")

                details = match.group("details")

                # ----------------------------------
                # SMTP rejection events
                # ----------------------------------

                if service == "smtpd":

                    lower_details = details.lower()

                    if in_period and (
                        lower_details.startswith("reject:")
                        or lower_details.startswith("milter-reject:")
                    ):

                        rejected_events.add(line.rstrip())

                if queue_id.upper() == "NOQUEUE":
                    continue

                # ----------------------------------
                # Identify authenticated sender
                # ----------------------------------

                if service == "smtpd":

                    sasl = sasl_pattern.search(details)

                    if sasl:

                        username = (
                            sasl.group(1)
                            .strip()
                            .lower()
                        )

                        previous = authenticated_messages.get(
                            queue_id
                        )

                        if (
                            previous is None
                            or timestamp > previous[0]
                        ):

                            authenticated_messages[queue_id] = (
                                timestamp,
                                username,
                            )

                # ----------------------------------
                # Message accepted by queue manager
                # ----------------------------------

                if service == "qmgr":

                    if details.startswith("from=<"):

                        previous = queued_messages.get(queue_id)

                        if (
                            previous is None
                            or timestamp < previous
                        ):

                            queued_messages[queue_id] = timestamp

                # ----------------------------------
                # Delivery events
                # ----------------------------------

                if service not in (
                    "smtp",
                    "lmtp",
                    "local",
                    "virtual",
                    "error",
                ):
                    continue

                if not in_period:
                    continue

                status_match = status_pattern.search(
                    details
                )

                recipient_match = recipient_pattern.search(
                    details
                )

                if not status_match or not recipient_match:
                    continue

                status = status_match.group(1).lower()

                recipient = (
                    recipient_match.group(1)
                    .strip()
                    .lower()
                )

                delivery_events.append(
                    (
                        timestamp,
                        queue_id,
                        service,
                        recipient,
                        status,
                    )
                )

    if readable_files == 0:

        raise RuntimeError(
            "Unable to read any mail log files"
        )

    if parsed_lines == 0:

        raise RuntimeError(
            "No valid mail log timestamps found"
        )

    # ------------------------------------------
    # Count accepted authenticated submissions
    # ------------------------------------------

    for queue_id, auth_data in authenticated_messages.items():

        auth_time, username = auth_data

        queued_at = queued_messages.get(queue_id)

        if queued_at is None:
            continue

        if queued_at < auth_time:
            continue

        if not cutoff <= queued_at <= now:
            continue

        if username not in registered_users:
            continue

        sent_queue_ids.add(queue_id)

        active_users.add(username)

    # ------------------------------------------
    # Process delivery results in time order
    # ------------------------------------------

    delivery_events.sort(
        key=lambda event: event[0]
    )

    for (
        timestamp,
        queue_id,
        service,
        recipient,
        status,
    ) in delivery_events:

        # Store latest delivery status per recipient.

        recipient_status[
            (queue_id, recipient)
        ] = status

        if status in ("bounced", "expired"):

            failed_queue_ids.add(queue_id)

        if status != "sent":
            continue

        auth_data = authenticated_messages.get(queue_id)

        authenticated = (
            auth_data is not None
            and auth_data[1] in registered_users
            and auth_data[0] <= timestamp
        )

        # Successfully delivered to local mailbox.

        if service in ("lmtp", "local", "virtual"):

            if recipient in registered_users:

                received_queue_ids.add(queue_id)

                if authenticated:

                    internal_queue_ids.add(queue_id)

        # Successfully handed to SMTP transport.

        elif service == "smtp":

            if authenticated:

                external_queue_ids.add(queue_id)

    # ------------------------------------------
    # Count unresolved deferred messages
    # ------------------------------------------

    deferred_queue_ids = {

        queue_id

        for (
            queue_id,
            recipient,
        ), status in recipient_status.items()

        if status == "deferred"

    }

    queue = get_mail_queue_stats()

    # ------------------------------------------
    # Return statistics
    # ------------------------------------------

    return {

        "active_users": len(active_users),

        "received": len(received_queue_ids),

        "sent": len(sent_queue_ids),

        "internal": len(internal_queue_ids),

        "external_sent": len(external_queue_ids),

        "failed": len(failed_queue_ids),

        "deferred": len(deferred_queue_ids),

        "rejected": len(rejected_events),

        "queue": (
            queue["total"]
            if queue["available"]
            else None
        ),

        "parsed_lines": parsed_lines,

        "unparsed_lines": unparsed_lines,

    }



def get_mail_queue_stats():

    stats = {
        "total": 0,
        "active": 0,
        "deferred": 0,
        "incoming": 0,
        "hold": 0,
        "maildrop": 0,
        "other": 0,
        "pending_recipients": 0,
        "total_size": 0,
        "oldest_age_minutes": 0,
        "available": False,
    }

    try:

        result = subprocess.run(
            ["/usr/sbin/postqueue", "-j"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )

        now = datetime.datetime.now(
            datetime.timezone.utc
        ).timestamp()

        oldest_arrival = None

        seen_queue_ids = set()

        for line in result.stdout.splitlines():

            if not line.strip():
                continue

            message = json.loads(line)

            queue_id = message.get("queue_id")

            # Prevent duplicate queue entries.
            if queue_id in seen_queue_ids:
                continue

            if queue_id:
                seen_queue_ids.add(queue_id)

            queue_name = message.get(
                "queue_name", "other"
            )

            stats["total"] += 1

            # Count messages by queue type.
            if queue_name in (
                "active",
                "deferred",
                "incoming",
                "hold",
                "maildrop",
            ):
                stats[queue_name] += 1

            else:
                stats["other"] += 1

            # Count pending recipients.
            stats["pending_recipients"] += len(
                message.get("recipients", [])
            )

            # Calculate total queued message size.
            stats["total_size"] += int(
                message.get("message_size", 0)
            )

            # Find oldest queued message.
            arrival_time = message.get(
                "arrival_time"
            )

            if arrival_time is not None:

                arrival_time = float(arrival_time)

                if (
                    oldest_arrival is None
                    or arrival_time < oldest_arrival
                ):
                    oldest_arrival = arrival_time

        if oldest_arrival is not None:

            stats["oldest_age_minutes"] = max(
                0,
                int((now - oldest_arrival) / 60),
            )

        stats["available"] = True

    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        TypeError,
    ) as exc:

        print(
            "Unable to retrieve mail queue statistics: "
            f"{type(exc).__name__}"
        )

    return stats




# ─────────────────────────────────────────────
# Discord formatting
# ─────────────────────────────────────────────


def create_report(days=None):
   if days is None:
       days = REPORT_DAYS


   days = int(days)


   if not 1 <= days <= 30:
       raise ValueError("days must be between 1 and 30")
      
   users = get_users()


   mailbox_total, mailboxes = (
       get_mailbox_stats(users)
   )


   disk = get_disk_stats()
   memory = get_memory_stats()


   mail = get_mail_stats(
       days
   )


   services = get_service_health()


   healthy = all(
       services.values()
   )


   top_mailboxes = "\n".join(
       f"**{i}.** `{item['email']}` "
       f"— {human_bytes(item['size'])}"
       for i, item in enumerate(
           mailboxes[:TOP_N],
           start=1
       )
   )


   if not top_mailboxes:
       top_mailboxes = "No mailboxes found."


   service_text = "\n".join(
       (
           "✅" if active else "❌"
       )
       + f" {service}"
       for service, active
       in services.items()
   )


   end = datetime.datetime.now()
   start = end - datetime.timedelta(
       days=days
   )


   date_range = (
       f"{start:%d %b %Y}"
       f" → "
       f"{end:%d %b %Y}"
   )


   status = (
       "✅ All core services healthy"
       if healthy
       else "⚠️ Service issue detected"
   )


   embed = {
       "title": f"📬 {COLLEGE_NAME} Mail Server Report",


       "description": (
           f"**{date_range}**\n"
           f"{status}"
       ),


       "fields": [
           {
               "name": "👥 Users",
               "value": (
                   f"Accounts: **{fmt_int(len(users))}**\n"
                   f"Active ({days}d): "
                   f"**{fmt_int(mail['active_users'])}**"
               ),
               "inline": True,
           },


           {
                "name": "✉️ Mail Activity",
                "value": (
                    f"Received: **{fmt_int(mail['received'])}**\n"
                    f"Sent: **{fmt_int(mail['sent'])}**\n"
                    f"Internal: **{fmt_int(mail['internal'])}**\n"
                    f"External sent: **{fmt_int(mail['external_sent'])}**\n"
                    f"Rejected: **{fmt_int(mail['rejected'])}**\n"
                    f"Failed: **{fmt_int(mail['failed'])}**\n"
                    f"Deferred: **{fmt_int(mail['deferred'])}**\n"
                    f"Queue: **{fmt_int(mail['queue']) if mail['queue'] is not None else 'Unavailable'}**"
                ),
                "inline": True,
            },


           {
               "name": "💾 Storage",
               "value": (
                   f"Mailboxes: **{human_bytes(mailbox_total)}**\n"
                   f"Disk used: **{disk['percent']:.1f}%**\n"
                   f"Disk free: **{human_bytes(disk['free'])}**"
               ),
               "inline": True,
           },


           {
               "name": "📦 Largest Mailboxes",
               "value": top_mailboxes,
               "inline": False,
           },


           {
               "name": "🖥️ Server",
               "value": (
                   f"RAM: **{memory['percent']:.1f}%**\n"
                   f"Load: **{get_load():.2f}**\n"
                   f"Uptime: **{get_uptime_days()} days**"
               ),
               "inline": True,
           },


           {
               "name": "⚙️ Services",
               "value": service_text,
               "inline": True,
           },
       ],


       "timestamp": (
           datetime.datetime.now(
               datetime.timezone.utc
           )
           .isoformat()
       ),
   }


   return {
       "username": f"{COLLEGE_NAME} Mail Server",
       "embeds": [embed],
   }




# ─────────────────────────────────────────────
# Discord webhook
# ─────────────────────────────────────────────


def send_discord(payload):
   data = json.dumps(
       payload
   ).encode("utf-8")


   url = WEBHOOK_URL


   # wait=true lets us verify Discord accepted
   # and created the message.
   separator = (
       "&"
       if "?" in url
       else "?"
   )


   url += separator + "wait=true"


   request = urllib.request.Request(
       url,
       data=data,
       headers={
           "Content-Type": "application/json",
           "User-Agent": "MIAB-Weekly-Report/1.0",
       },
       method="POST",
   )


   with urllib.request.urlopen(
       request,
       timeout=20
   ) as response:


       if response.status not in (
           200,
           204,
       ):
           raise RuntimeError(
               f"Discord returned HTTP "
               f"{response.status}"
           )




def main():
   parser = argparse.ArgumentParser()


   parser.add_argument(
       "--days",
       type=int,
       default=REPORT_DAYS,
       help="Report period in days (1-30)",
   )


   parser.add_argument(
       "--json",
       "--print",
       dest="json_output",
       action="store_true",
       help="Print report JSON instead of sending it",
   )


   args = parser.parse_args()


   if not 1 <= args.days <= 30:
       parser.error(
           "--days must be between 1 and 30"
       )


   payload = create_report(
       args.days
   )


   if args.json_output:
       print(
           json.dumps(
               payload,
               separators=(",", ":"),
           )
       )
       return


   if not WEBHOOK_URL:
       raise RuntimeError(
           "DISCORD_WEBHOOK_URL is not configured"
       )


   send_discord(payload)


   print(
       "Weekly report sent to Discord."
   )




if __name__ == "__main__":
   main()




