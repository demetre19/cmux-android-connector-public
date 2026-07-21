<p align="center">
  <img src="docs/assets/connector-logo.svg" width="256" alt="CMUX Android Connector logo">
</p>

<h1 align="center">CMUX Android Connector</h1>

<p align="center">A secure Android companion for CMUX over Tailscale.</p>

<p align="center">
  <a href="https://github.com/demetre19/cmux-android-connector-public/releases/latest/download/CMUX-Android-Connector.apk"><strong>Download the latest APK</strong></a>
</p>

## Current status

> **Independent project:** CMUX Android Connector is independently developed. It is not developed, sponsored, endorsed, or supported by Manaflow or the CMUX project.

This repository publishes public setup and security documentation. **No public APK is currently available.** The download link will activate only after the mandatory security and release gates pass and an approved signed release is published.

When a public release becomes available, install and use it at your own risk. Reasonable care has been taken to design, implement, and test the security controls, but no software can be guaranteed free from defects or vulnerabilities. Before installing, verify the APK SHA-256, package ID, version, and signing certificate against the release metadata. Keep both devices on the approved private Tailscale route, and never expose the gateway ports to the public internet.

Do not install connector APKs copied from chat messages, file-sharing services, or unofficial mirrors.

## What it does

CMUX Android Connector lets an Android 10+ phone or tablet reach a Mac running CMUX without exposing CMUX or a shell to the public internet. It provides Android-native access to authoritative CMUX workspaces, terminal rendering and input, the single-pane browser, and terminal-bound agent chat when the connected host advertises those capabilities.

On compact phones, the terminal detail header remains a single row: **Terminal**, **Image** when an exact terminal-bound upload target is available, **Browser**, and a down-chevron immediately to the right of **Browser**. The chevron expands or collapses the terminal shortcut panel. This compact arrangement is the app's standard layout.

The production route is deliberately narrow:

```text
Android connector
  -> official Tailscale app
  -> authenticated Mac gateway on TCP 58466
  -> CMUX Mobile Connect on the Mac
```

The phone never connects directly to raw CMUX TCP 58465. Initial pairing uses a short-lived one-time PIN from the Mac helper. Successful pairing replaces that PIN with a random device credential protected by macOS Keychain and Android Keystore-backed storage.

## Requirements

### Android

- Android 10 or newer
- official Tailscale app
- access to the same private tailnet as the Mac
- CMUX Android Connector from the approved download location, once announced

### Mac

- CMUX with Mobile or iOS Pairing enabled
- official Tailscale app
- Python 3
- administrator approval for the one-time PF firewall installation
- the five helper files published with the matching connector release

## Secure installation

Read [SECURE-INSTALL.md](SECURE-INSTALL.md) before pairing. The guided Mac entry point is:

```sh
./pair_cmux_android_connector.sh "exact phone Tailscale device name"
```

The installer must not be persisted until all of its positive and negative network checks pass. Normal connector use does not require SSH, ADB, RustDesk, port forwarding, a public relay, or a public web server.

## App updates

Once signed releases are approved, the app will support:

- **Check now** for a user-requested release check;
- optional automatic checks, rate-limited to at most once every 24 hours;
- verified in-app APK downloads from this repository's GitHub Releases;
- a manual fallback that opens this public repository.

Every downloaded APK must match the published SHA-256 checksum, connector package ID, newer version code, and release signing certificate pinned by the installed app. Android will still show its normal installation confirmation. The connector does not silently install updates or bypass platform security controls.

## Included public files

- `README.md`: product and release status
- `SECURE-INSTALL.md`: complete private-network installation and verification guide
- `pair_cmux_android_connector.sh`: guided pairing entry point
- `install_secure_cmux_connector.sh`: gateway, helper, and firewall installer
- `harden_cmux_mobile_listener.sh`: dedicated PF hardening helper
- `cmux_pairing_gateway.py`: authenticated Tailscale-only gateway
- `cmux_pairing_helper.applescript`: user-facing one-time PIN helper source

Approved APKs, `update.json`, checksums, provenance, and release notes will be published through this repository's GitHub Releases rather than committed to repository history.

## Security and safe use

CMUX Android Connector is designed to work only across a private Tailscale network. Normal use should not require router port forwarding, a public IP address, SSH, ADB, RustDesk, or a public relay.

### Set up the connection safely

- Install the official Tailscale app on both the Android device and the Mac, and sign both devices into the same private tailnet.
- Follow [SECURE-INSTALL.md](SECURE-INSTALL.md). The installer checks that only the selected phone can reach the connector gateway.
- Never expose TCP 58465 or TCP 58466 through a router, public firewall rule, public tunnel, or relay. TCP 58465 is the raw CMUX listener. TCP 58466 is the authenticated phone gateway. Both must remain private.
- Stop setup if the phone can connect directly to TCP 58465, if an unapproved device can reach TCP 58466, or if either port is reachable from the public internet.

### Protect pairing and app access

- Enter the one-time pairing PIN only in CMUX Android Connector. It expires after two minutes and should never be shared, photographed, pasted into an issue, or stored in notes.
- The connector will not ask you to paste a Mac password, bearer token, signing key, or reusable device secret into the app or a QR code. Stop if any instructions ask you to do this.
- Install APKs only from this repository's approved GitHub Releases. Avoid APKs sent through chat, email, file-sharing services, or unofficial mirrors.
- Revoke the saved phone credential before selling, resetting, replacing, or giving away either device.

### Treat terminal sessions as private

Terminal screens can contain commands, source code, file paths, clipboard contents, tokens, and other private information. Do not include terminal screenshots or copied terminal text in public issues. After maintenance, close temporary SSH, ADB, RustDesk, and port-forward sessions.

### If a device is lost or something looks wrong

1. Disconnect or remove the affected device from your Tailscale network.
2. On the Mac, run `./install_secure_cmux_connector.sh --revoke` to invalidate the saved phone credential.
3. Remove any public port-forward or firewall rule that exposes TCP 58465 or TCP 58466.
4. Report the problem through a [private GitHub security advisory](https://github.com/demetre19/cmux-android-connector-public/security/advisories/new).

When reporting a vulnerability, include the app version, Android version, what you expected, and the steps that caused the problem. Remove credentials, terminal contents, private hostnames, IP addresses, and sensitive file paths before submitting.

## Repository scope

This is the clean public distribution repository. Private engineering history, product requirement documents, implementation evidence, Android source, tests, credentials, and signing material are intentionally not published here.

No project license is granted by this repository until the licensing gate is resolved. Third-party notices and complete license texts will ship with an approved APK release.

---

Brought to you by [SEO Time Machines](https://seotimemachines.com/).
