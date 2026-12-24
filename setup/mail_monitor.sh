#!/bin/bash

set -e

echo "Installing Mail Server Monitoring..."

source /etc/mailinabox.conf

INSTALL_DIR="/opt/mail-monitor"
STATE_DIR="/var/lib/mail-monitor"
SYSTEMD_DIR="/etc/systemd/system"
SOURCE_DIR="tools/mail_monitor"

# ==========================================
# Create required directories
# ==========================================

install -d -o root -g root -m 755 "$INSTALL_DIR"

install -d -o root -g root -m 700 "$STATE_DIR"

# ==========================================
# Install Python virtual environment
# ==========================================

apt-get install -y python3-venv

if [ ! -x "$INSTALL_DIR/venv/bin/python" ]; then

    python3 -m venv "$INSTALL_DIR/venv"

fi

# ==========================================
# Install Python scripts
# ==========================================

for FILE in report.py monitor.py bot.py requirements.txt
do

    install -o root -g root -m 644 \
        "$SOURCE_DIR/$FILE" \
        "$INSTALL_DIR/$FILE"

done

# ==========================================
# Install dependencies
# ==========================================

"$INSTALL_DIR/venv/bin/python" \
    -m pip install \
    -r "$INSTALL_DIR/requirements.txt"

# ==========================================
# Validate Python syntax
# ==========================================

"$INSTALL_DIR/venv/bin/python" \
    -m py_compile \
    "$INSTALL_DIR/report.py" \
    "$INSTALL_DIR/monitor.py" \
    "$INSTALL_DIR/bot.py"

# ==========================================
# Install systemd services and timers
# ==========================================

for UNIT in \
    mail-monitor.service \
    mail-monitor.timer \
    mail-report.service \
    mail-report.timer \
    mail-report-bot.service
do

    install -o root -g root -m 644 \
        "conf/$UNIT" \
        "$SYSTEMD_DIR/$UNIT"

done

# ==========================================
# Reload systemd
# ==========================================

systemctl daemon-reload

# ==========================================
# Enable services and timers
# ==========================================

systemctl enable mail-monitor.timer

systemctl enable mail-report.timer

systemctl enable mail-report-bot.service

# ==========================================
# Start or restart monitoring
# ==========================================

systemctl restart mail-monitor.timer

systemctl restart mail-report.timer

systemctl restart mail-report-bot.service

echo "Mail Server Monitoring installed successfully."