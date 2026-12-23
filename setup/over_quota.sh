#!/bin/bash

# Check sender mailbox storage quota in Roundcube.

echo "Setting up storage quota checking plugin"

PLUGIN_DIR="/usr/local/lib/roundcubemail/plugins/sendquota"

mkdir -p "$PLUGIN_DIR"

echo "Writing PHP quota handler..."

cat > "$PLUGIN_DIR/sendquota.php" <<'EOF'
<?php

class sendquota extends rcube_plugin
{
    public $task = 'mail';

    function init()
    {
        $this->include_script('sendquota.js');

        $this->register_action(
            'plugin.quota_check',
            [$this, 'quota_check']
        );
    }

    function quota_check()
    {
        $rcmail = rcmail::get_instance();

        header('Content-Type: application/json');
        header('Cache-Control: no-store');

        try {

            // Ensure the request belongs to an authenticated user.
            if (!$rcmail->user || !$rcmail->user->ID) {
                http_response_code(401);

                echo json_encode([
                    'success' => false,
                    'error' => 'Authentication required'
                ]);

                exit;
            }

            // Retrieve quota through the existing IMAP connection.
            $storage = $rcmail->get_storage();

            $quotaInfo = $storage->get_quota('INBOX');

            // Do not interpret missing quota as zero available storage.
            if (
                !is_array($quotaInfo) ||
                !isset($quotaInfo['total']) ||
                !isset($quotaInfo['used'])
            ) {
                http_response_code(503);

                echo json_encode([
                    'success' => false,
                    'error' => 'Quota information unavailable'
                ]);

                exit;
            }

            // IMAP STORAGE quota values are in KiB.
            // Convert both values into bytes.
            $quota = (int) $quotaInfo['total'] * 1024;
            $used = (int) $quotaInfo['used'] * 1024;

            if ($quota <= 0 || $used < 0) {
                http_response_code(503);

                echo json_encode([
                    'success' => false,
                    'error' => 'Invalid storage quota information'
                ]);

                exit;
            }

            $remaining = max(0, $quota - $used);

            echo json_encode([
                'success' => true,
                'quota' => $quota,
                'used' => $used,
                'remaining' => $remaining,
                'unit' => 'bytes'
            ]);

        } catch (\Throwable $e) {

            error_log(
                'Sendquota error: ' . $e->getMessage()
            );

            http_response_code(500);

            echo json_encode([
                'success' => false,
                'error' => 'Unable to retrieve mailbox quota'
            ]);
        }

        exit;
    }
}
EOF

echo "Writing JavaScript quota checker..."

cat > "$PLUGIN_DIR/sendquota.js" <<'EOF'

window.rcmail && rcmail.addEventListener('init', function () {

    const target = document.querySelector("#attachment-list");

    if (!target) {
        return;
    }

    let timer = null;
    let revision = 0;

    const unitMap = {
        B: 1,
        KB: 1024,
        MB: 1024 ** 2,
        GB: 1024 ** 3,
        TB: 1024 ** 4,
        KIB: 1024,
        MIB: 1024 ** 2,
        GIB: 1024 ** 3,
        TIB: 1024 ** 4
    };

    function getTotalAttachmentSize() {

        const attachments = target.querySelectorAll("li");

        let totalSize = 0;

        for (const item of attachments) {

            const sizeText =
                item.querySelector('.attachment-size')
                    ?.textContent || "";

            const match = sizeText.match(
                /([\d.]+)\s*([KMGT]?I?B)/i
            );

            if (!match) {
                continue;
            }

            const size = Number(match[1]);

            const unit = match[2].toUpperCase();

            if (
                Number.isFinite(size) &&
                unitMap[unit]
            ) {
                totalSize += size * unitMap[unit];
            }
        }

        return totalSize;
    }

    async function checkQuota(currentRevision) {

        const totalSize = getTotalAttachmentSize();

        if (totalSize === 0) {
            return;
        }

        try {

            const resp = await fetch(
                '/mail/?_task=mail&_action=plugin.quota_check',
                {
                    cache: 'no-store',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                        'Accept': 'application/json'
                    }
                }
            );

            if (!resp.ok) {
                throw new Error(
                    `Quota API returned HTTP ${resp.status}`
                );
            }

            const data = await resp.json();

            // Ignore outdated responses.
            if (currentRevision !== revision) {
                return;
            }

            if (data.success !== true) {
                throw new Error(
                    data.error || "Quota check unsuccessful"
                );
            }

            if (
                data.unit !== 'bytes' ||
                typeof data.remaining !== 'number' ||
                !Number.isFinite(data.remaining) ||
                data.remaining < 0
            ) {
                throw new Error("Invalid quota response");
            }

            const remaining = data.remaining;

            console.log("Mailbox quota check:", {
                quota: data.quota,
                used: data.used,
                remaining: remaining,
                attachmentSize: totalSize,
                exceeded: totalSize > remaining
            });

            if (totalSize > remaining) {

                alert(
                    "Your attachments exceed your remaining " +
                    "mailbox quota. Please remove an attachment " +
                    "or free up mailbox storage."
                );

                // Do not automatically remove attachments.
            }

        } catch (err) {

            console.error(
                "Quota check failed:",
                err
            );

            // Never interpret an API failure as zero storage.
            // Never delete an attachment because a check failed.
        }
    }

    const observer = new MutationObserver(function () {

        revision++;

        clearTimeout(timer);

        const currentRevision = revision;

        timer = setTimeout(function () {
            checkQuota(currentRevision);
        }, 300);
    });

    observer.observe(target, {
        childList: true,
        subtree: false
    });
});

EOF

echo "Validating PHP syntax..."

php -l "$PLUGIN_DIR/sendquota.php" || exit 1

echo "Storage quota plugin installation complete."