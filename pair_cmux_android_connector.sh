#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
INSTALLER="$SCRIPT_DIR/install_secure_cmux_connector.sh"
GATEWAY_DIR="$HOME/Library/Application Support/CMUX Android Connector"
GATEWAY_SCRIPT="$GATEWAY_DIR/cmux_pairing_gateway.py"
GATEWAY_SOCKET="$GATEWAY_DIR/gateway.sock"
GATEWAY_PORT="${CMUX_GATEWAY_PORT:-58466}"

usage() {
    cat <<EOF
Usage: $0 ["phone Tailscale device name"]

Run this on the Mac that hosts CMUX. On a new Mac it starts the secure
installer for the selected Tailscale phone. On an installed Mac it prints the
exact Android pairing fields and a fresh two-minute, one-use PIN.
EOF
}

find_tailscale() {
    if command -v tailscale >/dev/null 2>&1; then
        command -v tailscale
        return
    fi
    for candidate in \
        "/Applications/Tailscale.app/Contents/MacOS/Tailscale" \
        "/opt/homebrew/bin/tailscale" \
        "/usr/local/bin/tailscale"
    do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    echo "Official Tailscale is not installed on this Mac." >&2
    exit 69
}

find_python() {
    for candidate in "/opt/homebrew/bin/python3" "/usr/local/bin/python3" "/usr/bin/python3"
    do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    echo "Python 3 is required to control the local pairing gateway." >&2
    exit 69
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
esac
if [ "$#" -gt 1 ]; then
    usage >&2
    exit 64
fi
if [ ! -x "$INSTALLER" ]; then
    echo "Missing secure installer: $INSTALLER" >&2
    exit 66
fi

PHONE_NAME="${1:-}"
if [ ! -x "$GATEWAY_SCRIPT" ] || [ ! -S "$GATEWAY_SOCKET" ]; then
    echo "The secure CMUX gateway is not installed yet."
    echo "The installer will require the reversible TEST and verified PERSIST safety gates."
    if [ -n "$PHONE_NAME" ]; then
        "$INSTALLER" "$PHONE_NAME"
    else
        "$INSTALLER"
    fi
fi
if [ ! -x "$GATEWAY_SCRIPT" ] || [ ! -S "$GATEWAY_SOCKET" ]; then
    echo "The pairing gateway is not ready; no PIN was generated." >&2
    exit 69
fi

TAILSCALE=$(find_tailscale)
if ! "$TAILSCALE" status >/dev/null 2>&1; then
    echo "Tailscale is not connected on this Mac." >&2
    exit 69
fi
MAC_V4=$("$TAILSCALE" ip -4)
if [ -z "$MAC_V4" ]; then
    echo "Tailscale did not report this Mac's IPv4 address." >&2
    exit 69
fi
MAC_NAME=$(/usr/sbin/scutil --get ComputerName 2>/dev/null || /bin/hostname)
PYTHON=$(find_python)
PIN_OUTPUT=$("$PYTHON" "$GATEWAY_SCRIPT" rotate --control-socket "$GATEWAY_SOCKET")

cat <<EOF

On Android, open CMUX Android Connector > Add Computer and enter:
  Computer name:    $MAC_NAME
  Tailscale host:   $MAC_V4
  Port:             $GATEWAY_PORT

$PIN_OUTPUT

Tap Pair before the PIN expires. The PIN is not stored in this script,
written to disk, copied to the clipboard, or included in the route.
EOF
