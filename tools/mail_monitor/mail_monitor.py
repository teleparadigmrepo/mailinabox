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


import logging
import fcntl

ALERT_THRESHOLD = int(
    os.environ.get(
        "MAIL_ALERT_THRESHOLD", "10"
    )
)

STATE_DIR = Path("/var/lib/mail-monitor")

STATE_DB = STATE_DIR / "alerts.sqlite"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

logger = logging.getLogger("mail_monitor")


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
   """
   Handles normal rsyslog timestamps:


       Aug 24 10:22:15
   """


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


   now = datetime.datetime.now()


   result = datetime.datetime(
       now.year,
       MONTHS[month_name],
       int(match.group(2)),
       int(match.group(3)),
       int(match.group(4)),
       int(match.group(5)),
   )


   # Handle logs spanning New Year.
   if result > now + datetime.timedelta(days=1):
       result = result.replace(
           year=result.year - 1
       )


   return result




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
   cutoff = (
       datetime.datetime.now()
       - datetime.timedelta(days=days)
   )


   active_users = set()


   received_queue_ids = set()
   sent_queue_ids = set()
   failed_queue_ids = set()


   rejected = 0


   for path in iter_log_files():


       try:
           f = open_log(path)
       except OSError:
           continue


       with f:
           for line in f:


               timestamp = parse_log_date(
                   line
               )


               if not timestamp:
                   continue


               if timestamp < cutoff:
                   continue


               # IMAP/POP login
               login = re.search(
                   r"(?:imap|pop3)-login:"
                   r".*Login:"
                   r".*user=<([^>]+)>",
                   line,
                   re.I,
               )


               if login:
                   active_users.add(
                       login.group(1).lower()
                   )


               # Delivered to local mailbox
               match = re.search(
                   r"postfix/lmtp\[\d+\]: "
                   r"([A-Za-z0-9]+):"
                   r".*\bstatus=sent\b",
                   line,
                   re.I,
               )


               if match:
                   received_queue_ids.add(
                       match.group(1)
                   )


               # Delivered externally
               match = re.search(
                   r"postfix/smtp\[\d+\]: "
                   r"([A-Za-z0-9]+):"
                   r".*\bstatus=sent\b",
                   line,
                   re.I,
               )


               if match:
                   sent_queue_ids.add(
                       match.group(1)
                   )


               # Bounce/defer
               match = re.search(
                   r"postfix/(?:smtp|lmtp)"
                   r"\[\d+\]: "
                   r"([A-Za-z0-9]+):"
                   r".*\bstatus="
                   r"(?:bounced|deferred)\b",
                   line,
                   re.I,
               )


               if match:
                   failed_queue_ids.add(
                       match.group(1)
                   )


               # SMTP rejection before queue
               if re.search(
                   r"postfix/smtpd\[\d+\]:"
                   r".*NOQUEUE: reject:",
                   line,
                   re.I,
               ):
                   rejected += 1


   return {
       "active_users": len(active_users),
       "received": len(
           received_queue_ids
       ),
       "sent": len(
           sent_queue_ids
       ),
       "failed": len(
           failed_queue_ids
       ),
       "rejected": rejected,
   }


def get_daily_email_counts():

    today = datetime.date.today().isoformat()

    db_path = STORAGE_ROOT / "mail" / "users.sqlite"

    conn = sqlite3.connect(
        db_path.as_uri() + "?mode=ro",
        uri=True,
        timeout=10
    )

    try:

        conn.row_factory = sqlite3.Row

        rows = conn.execute("""
            SELECT
                email,
                daily_limit,
                emails_sent,
                last_reset
            FROM users
            WHERE last_reset = ?
              AND emails_sent > ?
            ORDER BY emails_sent DESC
        """, (
            today,
            ALERT_THRESHOLD
        )).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


def create_email_alert(user):

    return {
        "username": "Mail Server",

        "allowed_mentions": {
            "parse": []
        },

        "embeds": [
            {
                "title": "🚨 Daily Email Threshold Exceeded",

                "color": 15158332,

                "fields": [
                    {
                        "name": "Email Account",
                        "value": user["email"],
                        "inline": False
                    },
                    {
                        "name": "Emails Counted Today",
                        "value": str(user["emails_sent"]),
                        "inline": True
                    },
                    {
                        "name": "Alert Threshold",
                        "value": str(ALERT_THRESHOLD),
                        "inline": True
                    },
                    {
                        "name": "Daily Sending Limit",
                        "value": (
                            "Unlimited"
                            if user["daily_limit"] == 0
                            else str(user["daily_limit"])
                        ),
                        "inline": True
                    },
                    {
                        "name": "Date",
                        "value": user["last_reset"],
                        "inline": True
                    }
                ],

                "footer": {
                    "text": "KMCE Mail Server Monitoring"
                },

                "timestamp": datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat()
            }
        ]
    }

def check_daily_alerts():

    if not WEBHOOK_URL:
        logger.warning("Discord webhook not configured")
        return

    STATE_DIR.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700
    )

    with open(STATE_DIR / "monitor.lock", "a") as lock:

        try:
            fcntl.flock(
                lock,
                fcntl.LOCK_EX | fcntl.LOCK_NB
            )
        except BlockingIOError:
            return

        users = get_daily_email_counts()

        conn = sqlite3.connect(STATE_DB, timeout=10)

        failures = 0

        try:

            conn.execute("""
                CREATE TABLE IF NOT EXISTS sent_alerts (
                    email TEXT NOT NULL,
                    alert_date TEXT NOT NULL,
                    email_count INTEGER NOT NULL,

                    PRIMARY KEY (email, alert_date)
                )
            """)

            conn.commit()

            for user in users:

                email = user["email"]
                today = user["last_reset"]
                count = user["emails_sent"]

                existing = conn.execute("""
                    SELECT 1
                    FROM sent_alerts
                    WHERE email = ?
                      AND alert_date = ?
                """, (email, today)).fetchone()

                if existing:
                    continue

                try:

                    send_discord(
                        create_email_alert(user)
                    )

                except Exception:

                    logger.error(
                        "Failed to send alert for %s",
                        email
                    )

                    failures += 1
                    continue

                conn.execute("""
                    INSERT INTO sent_alerts (
                        email,
                        alert_date,
                        email_count
                    )
                    VALUES (?, ?, ?)
                """, (
                    email,
                    today,
                    count
                ))

                conn.commit()

                logger.info(
                    "Alert sent: %s, count=%d",
                    email,
                    count
                )

            cutoff = (
                datetime.date.today()
                - datetime.timedelta(days=30)
            ).isoformat()

            conn.execute("""
                DELETE FROM sent_alerts
                WHERE alert_date < ?
            """, (cutoff,))

            conn.commit()

        finally:
            conn.close()

        if failures:
            raise RuntimeError(
                f"{failures} Discord alerts failed"
            )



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
       "title": "📬 KMCE Mail Server Report",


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
                   f"Rejected: **{fmt_int(mail['rejected'])}**\n"
                   f"Failed: **{fmt_int(mail['failed'])}**"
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
       "username": "Mail Server",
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

   parser.add_argument(
        "--check-alerts",
        action="store_true",
        help="Check daily email sending thresholds"
    )

   parser.add_argument(
        "--daily-counts",
        action="store_true",
        help="Display accounts exceeding the threshold"
    )


   args = parser.parse_args()

   if args.check_alerts:
        check_daily_alerts()
        return

   if args.daily_counts:
        print(
            json.dumps(
                get_daily_email_counts(),
                indent=2
            )
        )
        return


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




