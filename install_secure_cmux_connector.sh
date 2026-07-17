#!/bin/sh
set -eu

CMUX_PORT="${CMUX_MOBILE_PORT:-58465}"
GATEWAY_PORT="${CMUX_GATEWAY_PORT:-58466}"
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
HARDENER="$SCRIPT_DIR/harden_cmux_mobile_listener.sh"
GATEWAY_SOURCE="$SCRIPT_DIR/cmux_pairing_gateway.py"
PIN_APP_SOURCE="$SCRIPT_DIR/cmux_pairing_helper.applescript"
GATEWAY_DIR="$HOME/Library/Application Support/CMUX Android Connector"
GATEWAY_SCRIPT="$GATEWAY_DIR/cmux_pairing_gateway.py"
GATEWAY_PLIST="$HOME/Library/LaunchAgents/dev.cmux.android-connector.gateway.plist"
GATEWAY_SOCKET="$GATEWAY_DIR/gateway.sock"
GATEWAY_LABEL="dev.cmux.android-connector.gateway"
PIN_APP="$HOME/Applications/CMUX Android Connector.app"

usage() {
    cat <<EOF
Usage:
  $0 ["phone Tailscale device name"]
  $0 --update
  $0 --rotate
  $0 --revoke
  $0 --status
  $0 --remove

Run this once on the Mac that hosts CMUX. The installer starts a user-owned
one-time-PIN gateway, installs a clickable PIN helper in ~/Applications,
restricts the stock CMUX listener to localhost plus this Mac's self-Tailscale
address, and lets only the selected phone reach the gateway through Tailscale.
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
    echo "Official Tailscale is not installed or connected on this Mac." >&2
    exit 69
}

find_cmux() {
    if command -v cmux >/dev/null 2>&1; then
        command -v cmux
        return
    fi
    for candidate in \
        "/Applications/cmux.app/Contents/Resources/bin/cmux" \
        "/opt/homebrew/bin/cmux" \
        "/usr/local/bin/cmux"
    do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    echo "CMUX CLI is required for exact terminal operations." >&2
    exit 69
}

run_hardener() {
    action=$1
    sudo /usr/bin/env \
        CMUX_MAC_TAILSCALE_IPV4="$MAC_V4" \
        CMUX_PHONE_TAILSCALE_IPV4="$PHONE_V4" \
        CMUX_MAC_TAILSCALE_IPV6="$MAC_V6" \
        CMUX_PHONE_TAILSCALE_IPV6="$PHONE_V6" \
        CMUX_MOBILE_PORT="$CMUX_PORT" \
        CMUX_GATEWAY_PORT="$GATEWAY_PORT" \
        "$HARDENER" "$action"
}

find_python() {
    for candidate in "/opt/homebrew/bin/python3" "/usr/local/bin/python3" "/usr/bin/python3"
    do
        if [ -x "$candidate" ]; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    echo "Python 3 is required to run the local CMUX pairing gateway." >&2
    exit 69
}

gateway_control() {
    command=$1
    if [ ! -x "$GATEWAY_SCRIPT" ]; then
        echo "CMUX pairing gateway is not installed. Run this installer first." >&2
        exit 69
    fi
    "$(find_python)" "$GATEWAY_SCRIPT" "$command" --control-socket "$GATEWAY_SOCKET"
}

gateway_status() {
    if [ -S "$GATEWAY_SOCKET" ] && [ -x "$GATEWAY_SCRIPT" ]; then
        gateway_control status
    else
        echo "CMUX pairing gateway: not running"
    fi
}

remove_gateway() {
    if [ -S "$GATEWAY_SOCKET" ] && [ -x "$GATEWAY_SCRIPT" ]; then
        gateway_control revoke || true
    fi
    /bin/launchctl bootout "gui/$(id -u)/$GATEWAY_LABEL" >/dev/null 2>&1 || true
    rm -f "$GATEWAY_PLIST" "$GATEWAY_SCRIPT" "$GATEWAY_SOCKET"
    rm -rf "$PIN_APP"
}

install_gateway() {
    python_path=$(find_python)
    cmux_cli=$(find_cmux)
    mkdir -p "$GATEWAY_DIR" "$HOME/Library/LaunchAgents"
    chmod 700 "$GATEWAY_DIR"
    /usr/bin/install -m 700 "$GATEWAY_SOURCE" "$GATEWAY_SCRIPT"
    mkdir -p "$HOME/Applications"
    rm -rf "$PIN_APP"
    /usr/bin/osacompile -o "$PIN_APP" "$PIN_APP_SOURCE"
    cat > "$GATEWAY_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$GATEWAY_LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$python_path</string>
        <string>$GATEWAY_SCRIPT</string>
        <string>serve</string>
        <string>--listen-v4</string>
        <string>$MAC_V4</string>
        <string>--listen-v6</string>
        <string>$MAC_V6</string>
        <string>--allowed-peer-v4</string>
        <string>$PHONE_V4</string>
        <string>--allowed-peer-v6</string>
        <string>$PHONE_V6</string>
        <string>--port</string>
        <string>$GATEWAY_PORT</string>
        <string>--upstream-host</string>
        <string>$MAC_V4</string>
        <string>--upstream-port</string>
        <string>$CMUX_PORT</string>
        <string>--control-socket</string>
        <string>$GATEWAY_SOCKET</string>
        <string>--cmux-cli</string>
        <string>$cmux_cli</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
EOF
    chmod 600 "$GATEWAY_PLIST"
    /usr/bin/plutil -lint "$GATEWAY_PLIST" >/dev/null
    /bin/launchctl bootout "gui/$(id -u)/$GATEWAY_LABEL" >/dev/null 2>&1 || true
    /bin/launchctl bootstrap "gui/$(id -u)" "$GATEWAY_PLIST"
    attempts=0
    while [ ! -S "$GATEWAY_SOCKET" ] && [ "$attempts" -lt 50 ]; do
        sleep 0.1
        attempts=$((attempts + 1))
    done
    if [ ! -S "$GATEWAY_SOCKET" ]; then
        echo "The CMUX pairing gateway did not become ready." >&2
        exit 70
    fi
}

update_gateway() {
    if [ ! -f "$GATEWAY_PLIST" ]; then
        echo "CMUX pairing gateway is not installed. Run this installer first." >&2
        exit 69
    fi
    listen_v4=$(/usr/libexec/PlistBuddy -c "Print :ProgramArguments:4" "$GATEWAY_PLIST")
    listen_port=$(/usr/libexec/PlistBuddy -c "Print :ProgramArguments:12" "$GATEWAY_PLIST")
    mkdir -p "$GATEWAY_DIR" "$HOME/Applications"
    chmod 700 "$GATEWAY_DIR"
    /usr/bin/install -m 700 "$GATEWAY_SOURCE" "$GATEWAY_SCRIPT"
    /usr/bin/plutil -lint "$GATEWAY_PLIST" >/dev/null
    /bin/launchctl bootout "gui/$(id -u)/$GATEWAY_LABEL" >/dev/null 2>&1 || true
    attempts=0
    while /usr/bin/nc -z -w 1 "$listen_v4" "$listen_port" >/dev/null 2>&1 && [ "$attempts" -lt 50 ]; do
        sleep 0.1
        attempts=$((attempts + 1))
    done
    if /usr/bin/nc -z -w 1 "$listen_v4" "$listen_port" >/dev/null 2>&1; then
        echo "The prior CMUX pairing gateway is still listening; refusing an overlapping update." >&2
        exit 70
    fi
    rm -f "$GATEWAY_SOCKET"
    /bin/launchctl bootstrap "gui/$(id -u)" "$GATEWAY_PLIST"
    attempts=0
    while [ "$attempts" -lt 600 ]; do
        if [ -S "$GATEWAY_SOCKET" ] && gateway_control status >/dev/null 2>&1; then
            break
        fi
        sleep 0.1
        attempts=$((attempts + 1))
    done
    if [ ! -S "$GATEWAY_SOCKET" ] || ! gateway_control status >/dev/null 2>&1; then
        echo "The updated CMUX pairing gateway did not become ready." >&2
        exit 70
    fi
    echo "CMUX pairing gateway updated without rotating or revoking the paired phone credential."
    gateway_status
}

case "${1:-}" in
    --help|-h)
        usage
        exit 0
        ;;
    --update)
        update_gateway
        exit 0
        ;;
    --rotate)
        gateway_control rotate
        exit 0
        ;;
    --revoke)
        gateway_control revoke
        exit 0
        ;;
    --status)
        gateway_status
        sudo "$HARDENER" status
        exit 0
        ;;
    --remove)
        remove_gateway
        sudo "$HARDENER" remove
        exit 0
        ;;
esac

if [ "$#" -gt 1 ]; then
    usage >&2
    exit 64
fi
if [ ! -x "$HARDENER" ]; then
    echo "Missing executable firewall helper: $HARDENER" >&2
    exit 66
fi
if [ ! -x "$GATEWAY_SOURCE" ]; then
    echo "Missing executable pairing gateway: $GATEWAY_SOURCE" >&2
    exit 66
fi
if [ ! -f "$PIN_APP_SOURCE" ]; then
    echo "Missing clickable PIN helper source: $PIN_APP_SOURCE" >&2
    exit 66
fi
for port_name in CMUX_MOBILE_PORT CMUX_GATEWAY_PORT
do
    eval "port_value=\${$port_name:-}"
    if [ -z "$port_value" ]; then
        if [ "$port_name" = "CMUX_MOBILE_PORT" ]; then
            port_value=$CMUX_PORT
        else
            port_value=$GATEWAY_PORT
        fi
    fi
    case "$port_value" in
        ''|*[!0-9]*)
            echo "$port_name must be a numeric TCP port." >&2
            exit 64
            ;;
    esac
    if [ "$port_value" -lt 1 ] || [ "$port_value" -gt 65535 ]; then
        echo "$port_name must be between 1 and 65535." >&2
        exit 64
    fi
done

TAILSCALE=$(find_tailscale)
if ! "$TAILSCALE" status >/dev/null 2>&1; then
    echo "Tailscale is not connected on this Mac." >&2
    exit 69
fi

PHONE_NAME="${1:-}"
if [ -z "$PHONE_NAME" ]; then
    echo "Connected Tailscale devices:"
    "$TAILSCALE" status
    printf '\nEnter the exact phone device name shown above: '
    IFS= read -r PHONE_NAME
fi
if [ -z "$PHONE_NAME" ]; then
    echo "A phone Tailscale device name is required." >&2
    exit 64
fi

STATUS_FILE=$(mktemp -t cmux-tailscale-status)
LOOKUP_FILE=$(mktemp -t cmux-tailscale-lookup).js
cleanup() {
    rm -f "$STATUS_FILE" "$LOOKUP_FILE"
}
trap cleanup EXIT HUP INT TERM
"$TAILSCALE" status --json > "$STATUS_FILE"
cat > "$LOOKUP_FILE" <<'JXA'
function run(argv) {
    const app = Application.currentApplication();
    app.includeStandardAdditions = true;
    const state = JSON.parse(app.read(Path(argv[0])));
    const needle = argv[1].trim().toLowerCase().replace(/\.$/, "");
    const peers = Object.keys(state.Peer || {}).map(key => state.Peer[key]);
    const matches = peers.filter(peer => {
        const host = String(peer.HostName || "").toLowerCase();
        const dns = String(peer.DNSName || "").toLowerCase().replace(/\.$/, "");
        const dnsLabel = dns.split(".")[0];
        return host === needle || dns === needle || dnsLabel === needle;
    });
    if (matches.length !== 1) {
        throw new Error("Expected one exact Tailscale peer named '" + argv[1] + "'; found " + matches.length + ".");
    }
    const ips = matches[0].TailscaleIPs || [];
    const ipv4 = ips.find(ip => ip.indexOf(":") === -1) || "";
    const ipv6 = ips.find(ip => ip.indexOf(":") !== -1) || "";
    if (!ipv4 || !ipv6) {
        throw new Error("The selected phone must have both Tailscale IPv4 and IPv6 addresses.");
    }
    return ipv4 + "|" + ipv6 + "|" + String(matches[0].HostName || argv[1]);
}
JXA

PHONE_RECORD=$(/usr/bin/osascript -l JavaScript "$LOOKUP_FILE" "$STATUS_FILE" "$PHONE_NAME")
OLD_IFS=$IFS
IFS='|'
set -- $PHONE_RECORD
IFS=$OLD_IFS
PHONE_V4=$1
PHONE_V6=$2
PHONE_LABEL=$3
MAC_V4=$("$TAILSCALE" ip -4)
MAC_V6=$("$TAILSCALE" ip -6)

cat <<EOF

Secure CMUX connector target:
  Phone:        $PHONE_LABEL ($PHONE_V4, $PHONE_V6)
  Mac:          $MAC_V4, $MAC_V6
  Gateway:      TCP $GATEWAY_PORT (one-time PIN + saved device credential)
  Raw CMUX:     TCP $CMUX_PORT (localhost + this Mac's self-Tailscale address only)

Normal phone use will require only CMUX Android Connector and Tailscale.
RustDesk, Termux SSH, and ADB are not runtime dependencies.
EOF
printf '\nType TEST to load reversible live rules, or press Return to cancel: '
IFS= read -r CONFIRM_TEST
if [ "$CONFIRM_TEST" != "TEST" ]; then
    echo "Cancelled without changing PF."
    exit 0
fi

run_hardener test
install_gateway
printf '\n'
gateway_control rotate
cat <<EOF

Before persistence, prove all paths:
  1. On the phone, scan CMUX's pairing QR to fill the route, then enter the one-time PIN.
  2. Open a terminal and verify that it renders and accepts input.
  3. Verify ordinary LAN clients cannot open TCP $GATEWAY_PORT or raw CMUX TCP $CMUX_PORT.
  4. Verify Tailscale clients cannot bypass the gateway by opening raw CMUX TCP $CMUX_PORT.

Do not persist if the authenticated Tailscale path fails or either raw/LAN path succeeds.
EOF
printf '\nType PERSIST only after Tailscale=PASS and LAN=BLOCKED: '
IFS= read -r CONFIRM_PERSIST
if [ "$CONFIRM_PERSIST" != "PERSIST" ]; then
    echo "Rules remain live only until PF is reloaded or the Mac restarts."
    echo "Run '$HARDENER remove' with sudo to remove them immediately."
    exit 0
fi

run_hardener persist
sudo "$HARDENER" status
cat <<EOF

Secure installation complete.
Open '$PIN_APP' whenever you need a fresh two-minute one-time PIN. Use
'$0 --revoke' to remove the saved phone credential and '$0 --status' to
inspect both the gateway and firewall. Keep CMUX and Tailscale running on the
Mac and Tailscale plus CMUX Android Connector running on the phone.
EOF
