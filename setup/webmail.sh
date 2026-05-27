#!/bin/bash
# Webmail with Roundcube
# ----------------------

source setup/functions.sh # load our functions
source /etc/mailinabox.conf # load global vars

# ### Installing Roundcube from Custom Git Repository

echo "Installing Roundcube from custom repository..."
apt_install \
	dbconfig-common \
	php"${PHP_VER}"-cli php"${PHP_VER}"-sqlite3 php"${PHP_VER}"-intl php"${PHP_VER}"-common php"${PHP_VER}"-curl php"${PHP_VER}"-imap \
	php"${PHP_VER}"-gd php"${PHP_VER}"-pspell php"${PHP_VER}"-mbstring php"${PHP_VER}"-xml libjs-jquery libjs-jquery-mousewheel libmagic1 \
	sqlite3 nodejs npm git unzip

# Install LESS compiler for CSS compilation
npm install -g less less-plugin-clean-css

# Define custom repository details
CUSTOM_GIT_REPO="https://github.com/teleparadigmrepo/roundcubemail.git"
CUSTOM_GIT_BRANCH="master"

# Plugin versions
PERSISTENT_LOGIN_VERSION=bde7b6840c7d91de627ea14e81cf4133cbb3c07a
HTML5_NOTIFIER_VERSION=68d9ca194212e15b3c7225eb6085dbcf02fd13d7
CARDDAV_VERSION=4.4.3
CARDDAV_HASH=74f8ba7aee33e78beb9de07f7f44b81f6071b644

# paths that are often reused.
RCM_DIR=/usr/local/lib/roundcubemail
RCM_PLUGIN_DIR=${RCM_DIR}/plugins
RCM_CONFIG=${RCM_DIR}/config/config.inc.php

# Check if update is needed
needs_update=0
if [ ! -f ${RCM_DIR}/version ]; then
    needs_update=1
else
    CURRENT_COMMIT=$(cd ${RCM_DIR} 2>/dev/null && git rev-parse HEAD 2>/dev/null || echo "unknown")
    if [ "$CURRENT_COMMIT" != "$(cat ${RCM_DIR}/version 2>/dev/null)" ]; then
        needs_update=1
    fi
fi

# Install or update Roundcube
if [ $needs_update == 1 ]; then
    echo "Installing/Updating Roundcube from custom repository..."
    
    # Backup existing config
    if [ -f $RCM_CONFIG ]; then
        cp $RCM_CONFIG /tmp/roundcube_config_backup.inc.php
    fi
    
    # Remove old installation
    rm -rf $RCM_DIR
    
    # Clone from custom repository
    git clone --branch $CUSTOM_GIT_BRANCH --single-branch $CUSTOM_GIT_REPO $RCM_DIR
    
    if [ ! -d "$RCM_DIR" ]; then
        echo "ERROR: Failed to clone repository"
        exit 1
    fi
    
    cd $RCM_DIR
    
    # STEP 2.1: Install PHP dependencies with Composer
    echo "Installing PHP dependencies with Composer..."
    if [ ! -f composer.json ] && [ -f composer.json-dist ]; then
        cp composer.json-dist composer.json
    fi
    
    if [ -f composer.json ]; then
        # Download composer if not present
        if [ ! -f composer.phar ]; then
            php -r "copy('https://getcomposer.org/installer', 'composer-setup.php');"
            php composer-setup.php --quiet
            php -r "unlink('composer-setup.php');"
        fi
        php composer.phar install --no-dev --quiet
    fi
    
    # STEP 2.2: Install Javascript dependencies
    echo "Installing JavaScript dependencies..."
    if [ -f bin/install-jsdeps.sh ]; then
        chmod +x bin/install-jsdeps.sh
        ./bin/install-jsdeps.sh
    fi
    
    # Install plugins
    git_clone https://github.com/mfreiholz/Roundcube-Persistent-Login-Plugin.git $PERSISTENT_LOGIN_VERSION '' ${RCM_PLUGIN_DIR}/persistent_login
    git_clone https://github.com/kitist/html5_notifier.git $HTML5_NOTIFIER_VERSION '' ${RCM_PLUGIN_DIR}/html5_notifier
    
    wget_verify \
        https://github.com/mstilkerich/rcmcarddav/releases/download/v${CARDDAV_VERSION}/carddav-v${CARDDAV_VERSION}.tar.gz \
        $CARDDAV_HASH \
        /tmp/carddav.tar.gz
    tar -C ${RCM_PLUGIN_DIR} -zxf /tmp/carddav.tar.gz
    rm -f /tmp/carddav.tar.gz
    
    # STEP 8: Compile CSS files for Elastic skin (CRITICAL!)
    echo "Compiling CSS files for Elastic skin..."
    if [ -d skins/elastic/styles ]; then
        cd skins/elastic
        
        # Compile main stylesheet
        if command -v lessc &> /dev/null; then
            lessc --clean-css="--s1 --advanced" styles/styles.less > styles/styles.min.css 2>/dev/null || \
            lessc styles/styles.less styles.min.css
            
            lessc --clean-css="--s1 --advanced" styles/print.less > styles/print.min.css 2>/dev/null || \
            lessc styles/print.less print.min.css
            
            lessc --clean-css="--s1 --advanced" styles/embed.less > styles/embed.min.css 2>/dev/null || \
            lessc styles/embed.less embed.min.css
            
            echo "CSS compilation complete"
        else
            echo "WARNING: lessc not found, CSS may not work properly"
        fi
        cd ../..
    fi

# Generate secret key
SECRET_KEY=$(dd if=/dev/urandom bs=1 count=32 2>/dev/null | base64 | sed s/=//g)

# Create configuration file (same as original Mail-in-a-Box)
cat > $RCM_CONFIG <<EOF;
<?php
/*
 * Do not edit. Written by Mail-in-a-Box. Regenerated on updates.
 */
\$config = array();
\$config['log_dir'] = '/var/log/roundcubemail/';
\$config['temp_dir'] = '/var/tmp/roundcubemail/';
\$config['db_dsnw'] = 'sqlite:///$STORAGE_ROOT/mail/roundcube/roundcube.sqlite?mode=0640';
\$config['imap_host'] = 'ssl://localhost:993';
\$config['imap_conn_options'] = array(
  'ssl'         => array(
     'verify_peer'  => false,
     'verify_peer_name'  => false,
   ),
 );
\$config['imap_timeout'] = 15;
\$config['smtp_host'] = 'tls://127.0.0.1';
\$config['smtp_conn_options'] = array(
  'ssl'         => array(
     'verify_peer'  => false,
     'verify_peer_name'  => false,
   ),
 );
\$config['support_url'] = 'https://mailinabox.email/';
\$config['product_name'] = '$PRIMARY_HOSTNAME Webmail';
\$config['cipher_method'] = 'AES-256-CBC'; # persistent login cookie and potentially other things
\$config['des_key'] = '$SECRET_KEY'; # 37 characters -> ~256 bits for AES-256, see above
\$config['plugins'] = array('html5_notifier', 'archive', 'zipdownload', 'password', 'managesieve', 'jqueryui', 'persistent_login', 'carddav');
\$config['skin'] = 'elastic';
\$config['login_autocomplete'] = 2;
\$config['login_username_filter'] = 'email';
\$config['password_charset'] = 'UTF-8';
\$config['junk_mbox'] = 'Spam';
\$config['session_path'] = '/mail/';
\$config['session_samesite'] = 'Strict';
\$config['quota_zero_as_unlimited'] = true;
\$config['max_message_size'] = 10485760; // in bytes → 10 MB -- This will change the Allowed attachment file size to 7.5MB
?>
EOF

# Configure CardDav
cat > ${RCM_PLUGIN_DIR}/carddav/config.inc.php <<EOF;
<?php
/* Do not edit. Written by Mail-in-a-Box. Regenerated on updates. */
\$prefs['_GLOBAL']['hide_preferences'] = true;
\$prefs['_GLOBAL']['suppress_version_warning'] = true;
\$prefs['ownCloud'] = array(
	 'name'         =>  'ownCloud',
	 'username'     =>  '%u', // login username
	 'password'     =>  '%p', // login password
	 'url'          =>  'https://${PRIMARY_HOSTNAME}/cloud/remote.php/dav/addressbooks/users/%u/contacts/',
	 'active'       =>  true,
	 'readonly'     =>  false,
	 'refresh_time' => '02:00:00',
	 'fixed'        =>  array('username','password'),
	 'preemptive_auth' => '1',
	 'hide'        =>  false,
);
?>
EOF

# Create writable directories.
mkdir -p /var/log/roundcubemail /var/tmp/roundcubemail "$STORAGE_ROOT/mail/roundcube"
chown -R www-data:www-data /var/log/roundcubemail /var/tmp/roundcubemail "$STORAGE_ROOT/mail/roundcube"

# Ensure the log file monitored by fail2ban exists, or else fail2ban can't start.
sudo -u www-data touch /var/log/roundcubemail/errors.log

# Password changing plugin settings
# The config comes empty by default, so we need the settings
# we're not planning to change in config.inc.dist...
cp ${RCM_PLUGIN_DIR}/password/config.inc.php.dist \
	${RCM_PLUGIN_DIR}/password/config.inc.php

tools/editconf.py ${RCM_PLUGIN_DIR}/password/config.inc.php \
	"\$config['password_minimum_length']=8;" \
	"\$config['password_db_dsn']='sqlite:///$STORAGE_ROOT/mail/users.sqlite';" \
	"\$config['password_query']='UPDATE users SET password=%P WHERE email=%u';" \
	"\$config['password_algorithm']='sha512-crypt';" \
	"\$config['password_algorithm_prefix']='{SHA512-CRYPT}';"

# so PHP can use doveadm, for the password changing plugin
usermod -a -G dovecot www-data

# set permissions so that PHP can use users.sqlite
# could use dovecot instead of www-data, but not sure it matters
chown root:www-data "$STORAGE_ROOT/mail"
chmod 775 "$STORAGE_ROOT/mail"
chown root:www-data "$STORAGE_ROOT/mail/users.sqlite"
chmod 664 "$STORAGE_ROOT/mail/users.sqlite"

# Fix Carddav permissions:
chown -f -R root:www-data ${RCM_PLUGIN_DIR}/carddav
# root:www-data need all permissions, others only read
chmod -R 774 ${RCM_PLUGIN_DIR}/carddav

# Run Roundcube database migration script (database is created if it does not exist)
php"$PHP_VER" ${RCM_DIR}/bin/updatedb.sh --dir ${RCM_DIR}/SQL --package roundcube
chown www-data:www-data "$STORAGE_ROOT/mail/roundcube/roundcube.sqlite"
chmod 664 "$STORAGE_ROOT/mail/roundcube/roundcube.sqlite"

# Patch the Roundcube code to eliminate an issue that causes postfix to reject our sqlite
# user database (see https://github.com/mail-in-a-box/mailinabox/issues/2185)
sed -i.miabold 's/^[^#]\+.\+PRAGMA journal_mode = WAL.\+$/#&/' \
/usr/local/lib/roundcubemail/program/lib/Roundcube/db/sqlite.php

# Because Roundcube wants to set the PRAGMA we just deleted from the source, we apply it here
# to the roundcube database (see https://github.com/roundcube/roundcubemail/issues/8035)
# Database should exist, created by migration script
hide_output sqlite3 "$STORAGE_ROOT/mail/roundcube/roundcube.sqlite" 'PRAGMA journal_mode=WAL;'

# Enable PHP modules.
phpenmod -v "$PHP_VER" imap
restart_service php"$PHP_VER"-fpm

echo "Roundcube installation complete!"