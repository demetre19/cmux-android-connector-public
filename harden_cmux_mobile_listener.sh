#!/bin/sh
set -eu

ANCHOR_NAME="com.apple/cmux-android-connector"
ANCHOR_FILE="/etc/pf.anchors/cmux-android-connector"
DAEMON_FILE="/Library/LaunchDaemons/dev.cmux.android-connector.pf.plist"
MAC_V4=""
PHONE_V4=""
MAC_V6=""
PHONE_V6=""
CMUX_PORT="${CMUX_MOBILE_PORT:-58465}"
GATEWAY_PORT="${CMUX_GATEWAY_PORT:-58466}"

require_root() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "Run with administrator privileges." >&2
        exit 1
    fi
}

load_configuration() {
    MAC_V4="${CMUX_MAC_TAILSCALE_IPV4:-}"
    PHONE_V4="${CMUX_PHONE_TAILSCALE_IPV4:-}"
    MAC_V6="${CMUX_MAC_TAILSCALE_IPV6:-}"
    PHONE_V6="${CMUX_PHONE_TAILSCALE_IPV6:-}"
    if [ -z "$MAC_V4" ] || [ -z "$PHONE_V4" ] || [ -z "$MAC_V6" ] || [ -z "$PHONE_V6" ]; then
        echo "Missing Tailscale addresses. Use install_secure_cmux_connector.sh or provide all CMUX_*_TAILSCALE_IPV4/IPV6 values." >&2
        exit 64
    fi
}

write_anchor() {
    umask 077
    cat > "$ANCHOR_FILE" <<EOF
# CMUX Android Connector: raw Mobile Connect accepts localhost and this Mac's
# exact self-Tailscale addresses; every phone and other source is blocked.
# The exact paired phone may reach only the authenticated Tailscale gateway.
pass in quick on lo0 proto tcp from any to any port = $CMUX_PORT keep state
# CMUX release builds reject loopback peers, so the authenticated gateway
# reaches the listener through this Mac's own exact Tailscale addresses.
pass in quick inet proto tcp from $MAC_V4 to $MAC_V4 port = $CMUX_PORT keep state
pass in quick inet6 proto tcp from $MAC_V6 to $MAC_V6 port = $CMUX_PORT keep state
block drop in quick proto tcp from any to any port = $CMUX_PORT
pass in quick inet proto tcp from $PHONE_V4 to $MAC_V4 port = $GATEWAY_PORT keep state
pass in quick inet6 proto tcp from $PHONE_V6 to $MAC_V6 port = $GATEWAY_PORT keep state
block drop in quick proto tcp from any to any port = $GATEWAY_PORT
EOF
    chown root:wheel "$ANCHOR_FILE"
    chmod 600 "$ANCHOR_FILE"
}

write_daemon() {
    cat > "$DAEMON_FILE" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>dev.cmux.android-connector.pf</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/sh</string>
        <string>-c</string>
        <string>/sbin/pfctl -e 2&gt;/dev/null || true; /sbin/pfctl -a com.apple/cmux-android-connector -f /etc/pf.anchors/cmux-android-connector</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
EOF
    chown root:wheel "$DAEMON_FILE"
    chmod 644 "$DAEMON_FILE"
    /usr/bin/plutil -lint "$DAEMON_FILE" >/dev/null
}

load_rules() {
    load_configuration
    write_anchor
    /sbin/pfctl -vnf "$ANCHOR_FILE" >/dev/null
    /sbin/pfctl -e >/dev/null 2>&1 || true
    /sbin/pfctl -a "$ANCHOR_NAME" -f "$ANCHOR_FILE"
}

test_rules() {
    require_root
    load_rules
    echo "Loaded CMUX raw-listener and authenticated-gateway firewall rules for live testing only."
    echo "Verify the phone reaches $MAC_V4:$GATEWAY_PORT while raw CMUX $MAC_V4:$CMUX_PORT and the Mac LAN paths remain blocked."
}

persist_rules() {
    require_root
    load_rules
    write_daemon
    /bin/launchctl bootout system/dev.cmux.android-connector.pf >/dev/null 2>&1 || true
    /bin/launchctl bootstrap system "$DAEMON_FILE"
    echo "Persisted the live-tested CMUX gateway firewall rules."
}

remove_rules() {
    require_root
    /bin/launchctl bootout system/dev.cmux.android-connector.pf >/dev/null 2>&1 || true
    /sbin/pfctl -a "$ANCHOR_NAME" -F rules >/dev/null 2>&1 || true
    rm -f "$DAEMON_FILE" "$ANCHOR_FILE"
    echo "Removed CMUX-specific rules; other PF rules and PF enablement were left unchanged."
}

status_rules() {
    require_root
    echo "CMUX anchor rules:"
    /sbin/pfctl -a "$ANCHOR_NAME" -sr
    echo "PF status:"
    /sbin/pfctl -s info
    if [ -f "$DAEMON_FILE" ]; then
        echo "Persistence: installed"
    else
        echo "Persistence: not installed"
    fi
}

case "${1:-}" in
    test) test_rules ;;
    persist) persist_rules ;;
    remove) remove_rules ;;
    status) status_rules ;;
    *)
        echo "Usage: $0 {test|persist|remove|status}" >&2
        exit 64
        ;;
esac
