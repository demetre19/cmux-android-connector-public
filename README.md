<p align="center">
  <img src="docs/assets/connector-logo.svg" width="256" alt="CMUX Android Connector logo">
</p>

<h1 align="center">CMUX Android Connector</h1>

<p align="center">A secure Android companion for CMUX over Tailscale.</p>

<p align="center">
  <a href="https://github.com/demetre19/cmux-android-connector-public/releases/latest/download/CMUX-Android-Connector.apk"><strong>Download the latest APK</strong></a>
</p>

## Current status

This repository publishes the public setup and security documentation for CMUX Android Connector. There is no approved public APK yet, so the download link becomes active with the first approved signed release.

Do not install connector APKs copied from chat messages, file-sharing services, or unofficial mirrors.

## What it does

CMUX Android Connector lets an Android 10+ phone or tablet reach a Mac running CMUX without exposing CMUX or a shell to the public internet. It provides Android-native access to authoritative CMUX workspaces, terminal rendering and input, the single-pane browser, and terminal-bound agent chat when the connected host advertises those capabilities.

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

## Security boundary

- Never expose TCP 58465 or TCP 58466 to the public internet.
- Never place a PIN, bearer token, reusable device secret, Mac password, or signing key in a QR code, issue, log, or release artifact.
- Keep terminal text, keystrokes, clipboard contents, prompts, tokens, and sensitive paths out of analytics and persistent logs.
- Stop temporary SSH, ADB, RustDesk, and port-forward access after maintenance.
- Revoke the saved phone credential before selling, resetting, or replacing either device.

Report suspected vulnerabilities through a private GitHub security advisory. Do not include credentials, terminal contents, or private network details in a public issue.

## Repository scope

This is the clean public distribution repository. Private engineering history, product requirement documents, implementation evidence, Android source, tests, credentials, and signing material are intentionally not published here.

No project license is granted by this repository until the licensing gate is resolved. Third-party notices and complete license texts will ship with an approved APK release.
