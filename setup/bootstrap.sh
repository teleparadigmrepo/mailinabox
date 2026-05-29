#!/bin/bash
#########################################################
# This script is intended to be run like this:
#
#   curl https://mailinabox.email/setup.sh | sudo bash
#
#########################################################
echo "Installing from Teleparadigm Reposistory"
if [ -z "$TAG" ]; then
	# If a version to install isn't explicitly given as an environment
	# variable, then install the latest version. But the latest version
	# depends on the machine's version of Ubuntu. Existing users need to
	# be able to upgrade to the latest version available for that version
	# of Ubuntu to satisfy the migration requirements.
	#
	# Also, the system status checks read this script for TAG = (without the
	# space, but if we put it in a comment it would confuse the status checks!)
	# to get the latest version, so the first such line must be the one that we
	# want to display in status checks.
	#
	# Allow point-release versions of the major releases, e.g. 22.04.1 is OK.
	UBUNTU_VERSION=$( lsb_release -d | sed 's/.*:\s*//' | sed 's/\([0-9]*\.[0-9]*\)\.[0-9]/\1/' )
	if [ "$UBUNTU_VERSION" == "Ubuntu 22.04 LTS" ]; then
		# This machine is running Ubuntu 22.04, which is supported by
		# Mail-in-a-Box versions 60 and later.
		TAG=v76
	elif [ "$UBUNTU_VERSION" == "Ubuntu 18.04 LTS" ]; then
		# This machine is running Ubuntu 18.04, which is supported by
		# Mail-in-a-Box versions 0.40 through 5x.
		echo "Support is ending for Ubuntu 18.04."
		echo "Please immediately begin to migrate your data to"
		echo "a new machine running Ubuntu 22.04. See:"
		echo "https://mailinabox.email/maintenance.html#upgrade"
		TAG=v57a
	elif [ "$UBUNTU_VERSION" == "Ubuntu 14.04 LTS" ]; then
		# This machine is running Ubuntu 14.04, which is supported by
		# Mail-in-a-Box versions 1 through v0.30.
		echo "Ubuntu 14.04 is no longer supported."
		echo "The last version of Mail-in-a-Box supporting Ubuntu 14.04 will be installed."
		TAG=v0.30
	else
		echo "This script may be used only on a machine running Ubuntu 14.04, 18.04, or 22.04."
		exit 1
	fi
fi

# Are we running as root?
if [[ $EUID -ne 0 ]]; then
	echo "This script must be run as root. Did you leave out sudo?"
	exit 1
fi

# Load /etc/environment variables.
# These variables are expected to be defined before installation starts.

# Required environment variables.
REQUIRED_ENV_VARS=(
	"COLLEGE_NAME"
	"HCAPTCHA_SITE_KEY"
	"HCAPTCHA_SECRET_KEY"	
)

if [ -f /etc/environment ]; then
	set -a
	. /etc/environment
	set +a
else
	echo "ERROR: /etc/environment file not found."
	echo "Please create /etc/environment and define the required variables before installing Mail-in-a-Box."
	for VAR_NAME in "${REQUIRED_ENV_VARS[@]}"; do
		echo "  - $VAR_NAME"
	done
	exit 1
fi

MISSING_ENV_VARS=()

for VAR_NAME in "${REQUIRED_ENV_VARS[@]}"; do
	if [ -z "${!VAR_NAME}" ]; then
		MISSING_ENV_VARS+=("$VAR_NAME")
	fi
done

if [ ${#MISSING_ENV_VARS[@]} -ne 0 ]; then
	echo "ERROR: Missing required environment variables in /etc/environment:"
	for VAR_NAME in "${MISSING_ENV_VARS[@]}"; do
		echo "  - $VAR_NAME"
	done

	echo
	echo "Installation stopped."
	echo "Please add the missing variables to /etc/environment and run the installer again."
	exit 1
fi

echo "All required environment variables are present."

# Clone the Mail-in-a-Box repository if it doesn't exist.
if [ ! -d "$HOME/mailinabox" ]; then
	if [ ! -f /usr/bin/git ]; then
		echo "Installing git . . ."
		apt-get -q -q update
		DEBIAN_FRONTEND=noninteractive apt-get -q -q install -y git < /dev/null
		echo
	fi

	if [ "$SOURCE" == "" ]; then
		SOURCE=https://github.com/teleparadigmrepo/emailserver.git
	fi

	echo "Downloading Mail-in-a-Box $TAG. . ."
	# git clone \
	# 	-b "$TAG" --depth 1 \
	# 	"$SOURCE" \
	# 	"$HOME/mailinabox" \
	# 	< /dev/null 2> /dev/null
	git clone \
		"$SOURCE" \
		"$HOME/mailinabox" \
		< /dev/null 2> /dev/null

	echo
fi

# Change directory to it.
cd "$HOME/mailinabox" || exit

# Update it.
# if [ "$TAG" != "$(git describe --always)" ]; then
# 	echo "Updating Mail-in-a-Box to $TAG . . ."
# 	git fetch --depth 1 --force --prune origin tag "$TAG"
# 	if ! git checkout -q "$TAG"; then
# 		echo "Update failed. Did you modify something in $PWD?"
# 		exit 1
# 	fi
# 	echo
# fi

echo "Fetching latest code from git..."
git fetch origin #downloads the latest changes from GitHub (but doesn't apply them yet)
git reset --hard origin/emailserver-2.0 #resets your working directory and staging area to match the latest commit from the emailserver-2.0 branch on GitHub
git clean -fd #removes untracked files and directories (like temp files, logs, etc.)

# Start setup script.
setup/start.sh
