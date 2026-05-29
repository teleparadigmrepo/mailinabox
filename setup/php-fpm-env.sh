PHP_FPM_SERVICE="php${PHP_VER}-fpm"
PHP_FPM_OVERRIDE_DIR="/etc/systemd/system/${PHP_FPM_SERVICE}.service.d"
PHP_FPM_OVERRIDE_FILE="${PHP_FPM_OVERRIDE_DIR}/env.conf"

mkdir -p "$PHP_FPM_OVERRIDE_DIR"

cat > "$PHP_FPM_OVERRIDE_FILE" <<'EOF'
[Service]
EnvironmentFile=/etc/environment
EOF

systemctl daemon-reload
systemctl restart "$PHP_FPM_SERVICE"

if systemctl is-active --quiet nginx; then
    systemctl reload nginx
fi