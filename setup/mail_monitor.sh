#!/bin/bash

set -Eeuo pipefail

trap 'echo "ERROR: Mail Monitor installation failed at line $LINENO (exit code $?)." >&2' ERR

echo "=========================================="
echo "Installing Mail Server Monitoring..."
echo "=========================================="

# Navigate to MIAB repository root.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

source /etc/mailinabox.conf

INSTALL_DIR="/opt/mail-monitor"
STATE_DIR="/var/lib/mail-monitor"
SYSTEMD_DIR="/etc/systemd/system"
SOURCE_DIR="tools/mail_monitor"

# ==========================================
# 1. Validate source files
# ==========================================

echo "[1/10] Validating source files..."

for FILE in report.py monitor.py bot.py requirements.txt
do
    if [ ! -f "$SOURCE_DIR/$FILE" ]; then
        echo "ERROR: Missing $SOURCE_DIR/$FILE" >&2
        exit 1
    fi
done

UNITS=(
    mail-monitor.service
    mail-monitor.timer
    mail-monitor.path
    mail-report.service
    mail-report.timer
    mail-report-bot.service
)

for UNIT in "${UNITS[@]}"
do
    if [ ! -f "conf/$UNIT" ]; then
        echo "ERROR: Missing conf/$UNIT" >&2
        exit 1
    fi
done

echo "Source files validated."

# ==========================================
# 2. Create required directories
# ==========================================

echo "[2/10] Creating installation directories..."

install -d -o root -g root -m 755 "$INSTALL_DIR"

install -d -o root -g root -m 700 "$STATE_DIR"

# ==========================================
# 3. Install Python virtual environment
# ==========================================

echo "[3/10] Checking python3-venv..."

if dpkg-query -W -f='${Status}' python3-venv \
    2>/dev/null | grep -q '^install ok installed$'; then

    echo "python3-venv is already installed."

else

    echo "Installing python3-venv..."

    DEBIAN_FRONTEND=noninteractive \
    NEEDRESTART_MODE=l \
    apt-get install -y python3-venv

fi

# ==========================================
# 4. Create virtual environment
# ==========================================

echo "[4/10] Checking Python virtual environment..."

if [ ! -x "$INSTALL_DIR/venv/bin/python" ] || \
   ! "$INSTALL_DIR/venv/bin/python" -m pip --version >/dev/null 2>&1; then

    echo "Creating or repairing virtual environment..."

    python3 -m venv "$INSTALL_DIR/venv"

else

    echo "Virtual environment already exists."

fi

PYTHON="$INSTALL_DIR/venv/bin/python"

"$PYTHON" --version

# ==========================================
# 5. Install Python scripts
# ==========================================

echo "[5/10] Installing Python scripts..."

for FILE in report.py monitor.py bot.py requirements.txt
do

    echo "Installing $FILE..."

    install -o root -g root -m 644 \
        "$SOURCE_DIR/$FILE" \
        "$INSTALL_DIR/$FILE"

done

# ==========================================
# 6. Install Python dependencies
# ==========================================

echo "[6/10] Installing Python dependencies..."

"$PYTHON" -m pip install \
    --disable-pip-version-check \
    --no-input \
    --timeout 30 \
    --retries 3 \
    -r "$INSTALL_DIR/requirements.txt"

echo "Checking Python dependencies..."

"$PYTHON" -m pip check

"$PYTHON" -c "import discord; print('Discord.py version:', discord.__version__)"

# ==========================================
# 7. Validate Python syntax
# ==========================================

echo "[7/10] Validating Python scripts..."

"$PYTHON" -m py_compile \
    "$INSTALL_DIR/report.py" \
    "$INSTALL_DIR/monitor.py" \
    "$INSTALL_DIR/bot.py"

echo "Python syntax validated successfully."

# ==========================================
# 8. Install systemd services and timers
# ==========================================

echo "[8/10] Installing systemd units..."

for UNIT in "${UNITS[@]}"
do

    echo "Installing $UNIT..."

    install -o root -g root -m 644 \
        "conf/$UNIT" \
        "$SYSTEMD_DIR/$UNIT"

done

echo "Reloading systemd..."

systemctl daemon-reload

# ==========================================
# 9. Enable services and timers
# ==========================================

echo "[9/10] Enabling services and timers..."

systemctl enable mail-monitor.timer

systemctl enable mail-report.timer

systemctl enable mail-report-bot.service

systemctl enable mail-monitor.path

echo "Starting daily monitoring timer..."

systemctl restart mail-monitor.timer

echo "Starting weekly reporting timer..."

systemctl restart mail-report.timer

echo "Starting Discord bot..."

systemctl restart mail-report-bot.service

systemctl restart mail-monitor.path

# ==========================================
# 10. Verify installation
# ==========================================

echo "[10/10] Verifying installation..."

systemctl is-active --quiet mail-monitor.timer

systemctl is-active --quiet mail-report.timer

systemctl is-active --quiet mail-report-bot.service

systemctl is-active --quiet mail-monitor.path

echo "=========================================="
echo "Mail Server Monitoring installation completed."
echo "=========================================="

echo ""
echo "Monitoring timers:"

systemctl list-timers --all \
    mail-monitor.timer \
    mail-report.timer \
    --no-pager

echo ""
echo "Discord Bot Status:"

systemctl status mail-report-bot.service \
    --no-pager || true

echo ""
echo "Installation directory: $INSTALL_DIR"
echo "State directory: $STATE_DIR"
echo ""
echo "View bot logs using:"
echo "journalctl -u mail-report-bot.service -f"