# Secure installation

CMUX Android Connector uses a direct private path:

```text
Android connector -> official Tailscale -> authenticated gateway TCP 58466
                  -> Mac self-Tailscale CMUX Mobile Connect TCP 58465
```

Normal phone use requires only CMUX Android Connector and the official Tailscale app. RustDesk, Termux, SSH, ADB, port forwarding, and public relay services are not runtime dependencies.

The Mac must keep CMUX and Tailscale running. The phone must keep Tailscale connected.

## Why the Mac firewall step is required

CMUX Mobile Connect currently listens on TCP 58465 on all Mac interfaces. Tailscale encrypts and authenticates tailnet traffic, but stock CMUX does not require a separate phone credential before serving that listener.

The included Mac installer adds a small user-owned gateway and dedicated PF anchor that:

- permits localhost and only the Mac's exact self-Tailscale addresses to reach raw CMUX TCP 58465, because the release listener rejects loopback peers;
- blocks the phone and every other source from raw TCP 58465;
- exposes gateway TCP 58466 only on the Mac's Tailscale IPv4 and IPv6 addresses;
- permits only one selected phone's exact Tailscale IPv4 and IPv6 addresses to reach TCP 58466;
- requires an eight-digit, two-minute, one-use PIN with at most five attempts for initial pairing;
- stores the resulting random device secret in macOS Keychain and Android Keystore-backed storage;
- authenticates reconnects with a fresh HMAC-SHA256 challenge instead of asking for the PIN again;
- leaves SSH, Screen Sharing, RustDesk, and unrelated ports unchanged.

Seeing `*:58465` in `lsof` after installation is expected. The socket remains bound, while PF limits it to localhost and the Mac's exact self-Tailscale addresses used by the local gateway.

## Requirements

On the Mac:

- a supported macOS release with the built-in PF, LaunchDaemon, LaunchAgent, and Keychain services;
- CMUX with Mobile or iOS Pairing enabled;
- the official Tailscale app, connected to the intended tailnet;
- Python 3 from Apple Silicon Homebrew, Intel Homebrew, or `/usr/bin/python3`;
- an administrator account for the one-time firewall install;
- these files from the connector release in the same directory:
  - `pair_cmux_android_connector.sh`
  - `install_secure_cmux_connector.sh`
  - `harden_cmux_mobile_listener.sh`
  - `cmux_pairing_gateway.py`
  - `cmux_pairing_helper.applescript`

On the phone:

- Android 10 or newer;
- CMUX Android Connector;
- the official Tailscale app, connected to the same tailnet;
- the exact phone device name shown by `tailscale status` on the Mac.

The installer contains no signing key, bearer token, account secret, PIN, or reusable pairing credential. It generates the short-lived PIN only on the Mac after the gateway starts. The resulting random device secret is written to macOS Keychain and Android Keystore-backed storage, never to a QR code, command-line argument, plist, log, or release artifact. Never paste a Mac password into the app, a QR code, a chat, or a log. Enter it only into the local administrator prompt.

## One-time Mac setup

Open Terminal in the directory containing all five setup files, then run the guided pairing helper:

```sh
./pair_cmux_android_connector.sh "exact phone Tailscale device name"
```

If the device name is omitted, the installer lists the connected tailnet devices and asks for it.

On a new Mac, the helper runs the secure installer and retains its mandatory `TEST` and `PERSIST` proof gates. After installation, the same command prints the exact **Computer name**, **Tailscale host**, **Port**, and fresh one-use **PIN** to enter on Android. It never writes the PIN to disk or the clipboard. The lower-level installer remains available as `./install_secure_cmux_connector.sh "exact phone Tailscale device name"`.

The installer is architecture-independent and uses macOS system tools, Python 3, and the official Tailscale CLI. It checks the standard Tailscale app path and common Apple Silicon and Intel Homebrew paths. It then:

1. reads the Mac Tailscale IPv4 and IPv6 addresses;
2. resolves one exact phone device from Tailscale status;
3. shows the selected phone, Mac, raw CMUX port, and gateway port;
4. requires the literal confirmation `TEST`;
5. asks for local administrator approval and loads reversible live PF rules;
6. installs the gateway as a user LaunchAgent with a mode-0600 local control socket;
7. compiles `~/Applications/CMUX Android Connector.app` as the clickable one-time PIN helper;
8. generates and displays one two-minute PIN;
9. pauses for authenticated positive proof and raw/LAN negative proof;
10. persists the PF rules only after the literal confirmation `PERSIST`;
11. prints the installed rules, PF state, and persistence state.

Cancel at either confirmation prompt if any identity or address is unexpected.

## Required proof before persistence

Do not type `PERSIST` until all four checks pass.

### 1. Authenticated Tailscale gateway passes

On the phone, open CMUX Android Connector. Scan CMUX's pairing QR to prefill the approved private route, or enter the Mac's approved Tailscale hostname/address manually, then use:

- port `58466`;
- the eight-digit PIN shown by the installer or `~/Applications/CMUX Android Connector.app`.

Open a terminal and type harmless input. The terminal must render output and accept input.

Record this result as:

```text
Tailscale phone -> authenticated Mac gateway TCP 58466: PASS
```

### 2. The phone cannot bypass the gateway

From the same phone over Tailscale, probe raw CMUX TCP 58465. A timeout or refusal is required:

```text
Tailscale phone -> raw Mac CMUX TCP 58465: BLOCKED
```

### 3. Ordinary LAN paths are blocked

From a different device connected only through ordinary Wi-Fi or Ethernet, probe both Mac LAN ports:

```sh
nc -vz <mac-lan-ip> 58465
nc -vz <mac-lan-ip> 58466
```

A timeout or refusal is the expected result for both. A successful connection is a failure.

```text
LAN device -> raw CMUX TCP 58465: BLOCKED
LAN device -> gateway TCP 58466: BLOCKED
```

### 4. Credential reconnect works

Close and reopen the Android connector without generating another PIN. Confirm the saved Keystore-backed credential reconnects and the terminal still renders and accepts input.

Only then return to the waiting Mac installer and type:

```text
PERSIST
```

## Pairing controls, status, and rollback

For the normal pairing flow, print the exact Android fields and generate a fresh two-minute PIN:

```sh
./pair_cmux_android_connector.sh
```

Generate a fresh two-minute PIN. Rotation invalidates any unused earlier PIN:

```sh
./install_secure_cmux_connector.sh --rotate
```

Update the installed gateway and clickable helper without rotating or revoking the paired phone credential:

```sh
./install_secure_cmux_connector.sh --update
```

Revoke the paired phone credential before replacing or re-pairing the phone:

```sh
./install_secure_cmux_connector.sh --revoke
```

Read gateway state, active CMUX anchor rules, PF state, and persistence:

```sh
./install_secure_cmux_connector.sh --status
```

Remove the LaunchAgent, revoke its Keychain credential, and remove only the connector-specific PF anchor and persistence files:

```sh
./install_secure_cmux_connector.sh --remove
```

Removal leaves unrelated PF rules and PF enablement unchanged.

Run the full installer again after any of these changes:

- replacing the phone;
- resetting or re-registering either Tailscale device;
- changing the phone or Mac Tailscale identity;
- changing the CMUX Mobile Connect port;
- migrating CMUX to another Mac.

The script refuses ambiguous phone names and refuses to proceed unless both selected devices have Tailscale IPv4 and IPv6 addresses.

## Normal operation after setup

Keep these running:

- Mac: CMUX and Tailscale;
- phone: CMUX Android Connector and Tailscale.

Turn off maintenance access when it is not actively needed:

- close the RustDesk TCP tunnel;
- stop Termux SSH with `pkill sshd`;
- stop ADB or wireless debugging;
- remove temporary port forwards.

RustDesk or Termux may be reopened briefly for an APK transfer or diagnostic check, but they must not become connector dependencies.

## Port review

On the Mac, review TCP listeners with:

```sh
lsof -nP -iTCP -sTCP:LISTEN
```

Expected connector-related state:

- CMUX may show `*:58465`, but PF permits only localhost and the Mac's exact self-Tailscale addresses to reach it;
- Python listens only on the Mac Tailscale addresses at TCP 58466;
- the exact-phone PF rule and gateway peer allowlist restrict who can reach TCP 58466;
- the connector does not require a public web server, SSH listener, or RustDesk listener.

Investigate every unexpected non-loopback listener. Do not disable unrelated services without understanding their owner and purpose.

On the phone, normal connector operation must not require port 8022 or another SSH listener. If Termux SSH was used for maintenance, stop it before treating the installation as complete.

## Tailscale policy scope

For a private two-device installation, the exact-source Mac PF rule is the enforced service boundary and avoids changing unrelated tailnet behavior. A tailnet-wide access policy is optional.

Add a Tailscale access-control rule before expanding the deployment to more users or devices. That policy should permit only the intended phone identity to the intended Mac identity on TCP 58466, explicitly deny phone access to raw TCP 58465, include positive and negative policy tests, and be validated before saving.

## Release packaging

Every connector release intended for installation must publish:

- the APK;
- `pair_cmux_android_connector.sh`;
- `install_secure_cmux_connector.sh`;
- `harden_cmux_mobile_listener.sh`;
- `cmux_pairing_gateway.py`;
- `cmux_pairing_helper.applescript`;
- this secure-install guide;
- SHA-256 checksums for all release files;
- release notes that state the tested CMUX and Android versions.

The Android APK cannot install a macOS firewall rule. Shipping the Mac scripts, clickable helper source, and guide beside the APK gives installers one reviewed, repeatable setup path without making the phone depend on a maintenance tool.
