#!/usr/bin/env python3
"""Tailscale-only one-time PIN gateway for stock CMUX Mobile Connect."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import secrets
import signal
import stat
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from typing import Protocol

PROTOCOL_VERSION = 1
DEFAULT_GATEWAY_PORT = 58466
DEFAULT_UPSTREAM_PORT = 58465
PIN_DIGITS = 8
PIN_LIFETIME_SECONDS = 120
MAX_PIN_ATTEMPTS = 5
HANDSHAKE_TIMEOUT_SECONDS = 10
MAX_HANDSHAKE_BYTES = 4096
KEYCHAIN_SERVICE = "dev.cmux.android-connector.gateway"
KEYCHAIN_ACCOUNT = "paired-phone"
PROOF_CONTEXT = b"cmux-android-gateway-v1\x00"
GATEWAY_SURFACE_CLOSE_METHOD = "gateway.surface.close"
GATEWAY_SURFACE_CLOSE_CAPABILITY = "gateway.surface.close.v1"
GATEWAY_SURFACE_NEW_TERMINAL_RIGHT_METHOD = "gateway.surface.new_terminal_right"
GATEWAY_SURFACE_ACTIONS_CAPABILITY = "gateway.surface.actions.v1"
GATEWAY_SURFACE_RENAME_METHOD = "gateway.surface.rename"
GATEWAY_SURFACE_RENAME_CAPABILITY = "gateway.surface.rename.v1"
MAX_RPC_FRAME_BYTES = 8 * 1024 * 1024
RPC_AUTH_PROBE_TIMEOUT_SECONDS = 10
SURFACE_ACTION_TIMEOUT_SECONDS = 10
DEFAULT_CMUX_CLI = "/opt/homebrew/bin/cmux"


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str, expected_size: int) -> bytes:
    if not isinstance(value, str) or len(value) > 256:
        raise ValueError("invalid encoded value")
    padding = "=" * (-len(value) % 4)
    decoded = base64.b64decode(value + padding, altchars=b"-_", validate=True)
    if len(decoded) != expected_size:
        raise ValueError("invalid encoded value size")
    return decoded


def challenge_proof(secret: bytes, challenge: bytes) -> bytes:
    return hmac.new(secret, PROOF_CONTEXT + challenge, hashlib.sha256).digest()


class CredentialStore(Protocol):
    def load(self) -> tuple[str, bytes] | None: ...
    def save(self, client_id: str, secret: bytes) -> None: ...
    def clear(self) -> None: ...


class KeychainCredentialStore:
    def load(self) -> tuple[str, bytes] | None:
        result = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            return None
        try:
            payload = json.loads(result.stdout)
            client_id = payload["client_id"]
            secret = _b64decode(payload["secret"], 32)
            if not isinstance(client_id, str) or not 1 <= len(client_id) <= 128:
                raise ValueError("invalid client id")
            return client_id, secret
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return None

    def save(self, client_id: str, secret: bytes) -> None:
        payload = json.dumps(
            {"client_id": client_id, "secret": _b64encode(secret)},
            separators=(",", ":"),
        )
        subprocess.run(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
                "-w",
                payload,
            ],
            check=True,
            capture_output=True,
            text=True,
        )

    def clear(self) -> None:
        subprocess.run(
            [
                "/usr/bin/security",
                "delete-generic-password",
                "-a",
                KEYCHAIN_ACCOUNT,
                "-s",
                KEYCHAIN_SERVICE,
            ],
            check=False,
            capture_output=True,
            text=True,
        )


class GatewayAuthority:
    def __init__(
        self,
        credential_store: CredentialStore,
        *,
        clock: Callable[[], float] = time.monotonic,
        pin_factory: Callable[[], str] | None = None,
    ) -> None:
        self.credential_store = credential_store
        self.clock = clock
        self.pin_factory = pin_factory or (
            lambda: "".join(secrets.choice("0123456789") for _ in range(PIN_DIGITS))
        )
        self._pin_digest: bytes | None = None
        self._pin_expires_at = 0.0
        self._pin_attempts = 0
        self._last_auth_event = "idle"

    def rotate_pin(self) -> tuple[str, int]:
        pin = self.pin_factory()
        if len(pin) != PIN_DIGITS or not pin.isascii() or not pin.isdigit():
            raise ValueError("PIN factory returned an invalid code")
        self._pin_digest = hashlib.sha256(pin.encode("ascii")).digest()
        self._pin_expires_at = self.clock() + PIN_LIFETIME_SECONDS
        self._pin_attempts = 0
        return pin, PIN_LIFETIME_SECONDS

    def pair(self, supplied_pin: str) -> tuple[str, bytes] | None:
        digest = hashlib.sha256(supplied_pin.encode("ascii", errors="ignore")).digest()
        valid_shape = (
            len(supplied_pin) == PIN_DIGITS
            and supplied_pin.isascii()
            and supplied_pin.isdigit()
        )
        active = self._pin_digest is not None and self.clock() <= self._pin_expires_at
        under_limit = self._pin_attempts < MAX_PIN_ATTEMPTS
        matches = self._pin_digest is not None and hmac.compare_digest(digest, self._pin_digest)
        if not (valid_shape and active and under_limit and matches):
            self._pin_attempts += 1
            if self._pin_attempts >= MAX_PIN_ATTEMPTS or not active:
                self._consume_pin()
            self._last_auth_event = "pair_rejected"
            return None
        self._consume_pin()
        self._last_auth_event = "pair_accepted"
        client_id = secrets.token_hex(16)
        secret = secrets.token_bytes(32)
        return client_id, secret

    def commit_pair(self, client_id: str, secret: bytes) -> None:
        self.credential_store.save(client_id, secret)
        self._last_auth_event = "pair_committed"

    def resume(self, client_id: str, challenge: bytes, supplied_proof: bytes) -> bool:
        credential = self.credential_store.load()
        if credential is None:
            self._last_auth_event = "resume_missing_credential"
            return False
        stored_id, secret = credential
        if not hmac.compare_digest(client_id, stored_id):
            self._last_auth_event = "resume_client_mismatch"
            return False
        expected = challenge_proof(secret, challenge)
        if not hmac.compare_digest(supplied_proof, expected):
            self._last_auth_event = "resume_proof_mismatch"
            return False
        self._last_auth_event = "resume_accepted"
        return True

    def revoke(self) -> None:
        self._consume_pin()
        self.credential_store.clear()

    def status(self) -> dict[str, object]:
        remaining = max(0, int(self._pin_expires_at - self.clock()))
        pin_active = self._pin_digest is not None and remaining > 0
        return {
            "paired": self.credential_store.load() is not None,
            "last_auth_event": self._last_auth_event,
            "pin_active": pin_active,
            "pin_expires_in_seconds": remaining,
            "pin_attempts_remaining": (
                max(0, MAX_PIN_ATTEMPTS - self._pin_attempts) if pin_active else 0
            ),
        }

    def _consume_pin(self) -> None:
        self._pin_digest = None
        self._pin_expires_at = 0.0
        self._pin_attempts = 0


async def _write_json(writer: asyncio.StreamWriter, payload: dict[str, object]) -> None:
    encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8") + b"\n"
    writer.write(encoded)
    await writer.drain()


async def _read_json(reader: asyncio.StreamReader) -> dict[str, object]:
    encoded = await asyncio.wait_for(
        reader.readline(),
        timeout=HANDSHAKE_TIMEOUT_SECONDS,
    )
    if not encoded or len(encoded) > MAX_HANDSHAKE_BYTES or not encoded.endswith(b"\n"):
        raise ValueError("invalid handshake frame")
    payload = json.loads(encoded)
    if not isinstance(payload, dict):
        raise ValueError("invalid handshake payload")
    return payload


class SurfaceActionError(Exception):
    pass


class SurfaceController(Protocol):
    async def close(self, *, window_id: str, workspace_id: str, surface_id: str) -> None: ...
    async def new_terminal_right(
        self,
        *,
        window_id: str,
        workspace_id: str,
        surface_id: str,
    ) -> None: ...
    async def rename(
        self,
        *,
        window_id: str,
        workspace_id: str,
        surface_id: str,
        title: str,
    ) -> None: ...


class CmuxCLISurfaceController:
    def __init__(self, cmux_cli: str) -> None:
        self.cmux_cli = cmux_cli

    async def close(self, *, window_id: str, workspace_id: str, surface_id: str) -> None:
        await self._run(
            "surface.close",
            self._target(window_id, workspace_id, surface_id),
        )

    async def new_terminal_right(
        self,
        *,
        window_id: str,
        workspace_id: str,
        surface_id: str,
    ) -> None:
        params: dict[str, object] = self._target(window_id, workspace_id, surface_id)
        params.update({"action": "new_terminal_right", "focus": False})
        await self._run("tab.action", params)
    async def rename(
        self,
        *,
        window_id: str,
        workspace_id: str,
        surface_id: str,
        title: str,
    ) -> None:
        _canonical_uuid(window_id)
        params: dict[str, object] = {
            "workspace_id": _canonical_uuid(workspace_id),
            "surface_id": _canonical_uuid(surface_id),
            "action": "rename",
            "title": title,
        }
        await self._run("tab.action", params)

    @staticmethod
    def _target(window_id: str, workspace_id: str, surface_id: str) -> dict[str, object]:
        return {
            "window_id": _canonical_uuid(window_id),
            "workspace_id": _canonical_uuid(workspace_id),
            "surface_id": _canonical_uuid(surface_id),
        }

    async def _run(self, method: str, params: dict[str, object]) -> None:
        process = await asyncio.create_subprocess_exec(
            self.cmux_cli,
            "rpc",
            method,
            json.dumps(params, separators=(",", ":")),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(process.communicate(), timeout=SURFACE_ACTION_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise SurfaceActionError("CMUX surface action timed out") from None
        if process.returncode != 0:
            raise SurfaceActionError("CMUX rejected surface action")


def _canonical_uuid(value: object) -> str:
    if not isinstance(value, str):
        raise SurfaceActionError("invalid surface target")
    try:
        return str(uuid.UUID(value))
    except ValueError:
        raise SurfaceActionError("invalid surface target") from None


def _encode_rpc_frame(payload: dict[str, object] | bytes) -> bytes:
    body = payload if isinstance(payload, bytes) else json.dumps(
        payload,
        separators=(",", ":"),
    ).encode("utf-8")
    if len(body) > MAX_RPC_FRAME_BYTES:
        raise ValueError("RPC frame too large")
    return len(body).to_bytes(4, "big") + body


async def _read_rpc_frame(reader: asyncio.StreamReader) -> bytes:
    size = int.from_bytes(await reader.readexactly(4), "big")
    if size > MAX_RPC_FRAME_BYTES:
        raise ValueError("RPC frame too large")
    return await reader.readexactly(size)


class AuthorizedMobileProxy:
    """Forwards Mobile RPC and locally adapts exact, Stack-authorized surface verbs."""

    def __init__(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
        upstream_reader: asyncio.StreamReader,
        upstream_writer: asyncio.StreamWriter,
        surface_controller: SurfaceController,
    ) -> None:
        self.client_reader = client_reader
        self.client_writer = client_writer
        self.upstream_reader = upstream_reader
        self.upstream_writer = upstream_writer
        self.surface_controller = surface_controller
        self.client_write_lock = asyncio.Lock()
        self.upstream_write_lock = asyncio.Lock()
        self.pending_auth_probes: dict[str, asyncio.Future[dict[str, object]]] = {}
        self.operations: set[asyncio.Task[None]] = set()

    async def run(self) -> None:
        directions = {
            asyncio.create_task(self._read_client()),
            asyncio.create_task(self._read_upstream()),
        }
        done, pending = await asyncio.wait(directions, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in self.operations:
            task.cancel()
        await asyncio.gather(*done, *pending, *self.operations, return_exceptions=True)

    async def _read_client(self) -> None:
        while True:
            frame = await _read_rpc_frame(self.client_reader)
            request = self._json_object(frame)
            method = request.get("method") if request is not None else None
            operation = {
                GATEWAY_SURFACE_CLOSE_METHOD: "close",
                GATEWAY_SURFACE_NEW_TERMINAL_RIGHT_METHOD: "new_terminal_right",
                GATEWAY_SURFACE_RENAME_METHOD: "rename",
            }.get(method)
            if request is None or operation is None:
                await self._write_upstream(frame)
                continue
            task = asyncio.create_task(self._perform_surface_operation(request, operation))
            self.operations.add(task)
            task.add_done_callback(self.operations.discard)

    async def _read_upstream(self) -> None:
        while True:
            frame = await _read_rpc_frame(self.upstream_reader)
            response = self._json_object(frame)
            response_id = response.get("id") if response is not None else None
            probe = self.pending_auth_probes.get(response_id) if isinstance(response_id, str) else None
            if probe is not None:
                if not probe.done():
                    probe.set_result(response)
                continue
            await self._write_client(frame)

    @staticmethod
    def _json_object(frame: bytes) -> dict[str, object] | None:
        try:
            value = json.loads(frame)
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return value if isinstance(value, dict) else None

    async def _perform_surface_operation(
        self,
        request: dict[str, object],
        operation: str,
    ) -> None:
        request_id = request.get("id")
        params = request.get("params")
        if not isinstance(request_id, str) or not isinstance(params, dict):
            await self._error(request_id, "invalid_params", "Invalid surface action request")
            return
        try:
            target = {
                "window_id": _canonical_uuid(params.get("window_id")),
                "workspace_id": _canonical_uuid(params.get("workspace_id")),
                "surface_id": _canonical_uuid(params.get("surface_id")),
            }
        except SurfaceActionError:
            await self._error(request_id, "invalid_params", "Invalid surface action target")
            return

        title: str | None = None
        if operation == "rename":
            raw_title = params.get("title")
            if not isinstance(raw_title, str):
                await self._error(request_id, "invalid_params", "Invalid terminal title")
                return
            title = raw_title.strip()
            if not title or len(title) > 1024:
                await self._error(request_id, "invalid_params", "Invalid terminal title")
                return

        probe_id = f"gateway-auth-{secrets.token_hex(16)}"
        loop = asyncio.get_running_loop()
        probe: asyncio.Future[dict[str, object]] = loop.create_future()
        self.pending_auth_probes[probe_id] = probe
        auth_probe: dict[str, object] = {
            "id": probe_id,
            "method": "mobile.workspace.list",
            "params": {},
        }
        auth = request.get("auth")
        if isinstance(auth, dict):
            auth_probe["auth"] = auth
        try:
            await self._write_upstream(_encode_rpc_frame(auth_probe)[4:])
            authorization = await asyncio.wait_for(
                probe,
                timeout=RPC_AUTH_PROBE_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            await self._error(request_id, "deadline_exceeded", "Authorization check timed out")
            return
        finally:
            self.pending_auth_probes.pop(probe_id, None)

        if authorization.get("ok") is not True:
            denied = dict(authorization)
            denied["id"] = request_id
            await self._write_client(_encode_rpc_frame(denied)[4:])
            return
        if not self._authorization_includes_target(authorization, target):
            await self._error(request_id, "forbidden", "Surface is outside the authorized topology")
            return

        try:
            if operation == "close":
                await self.surface_controller.close(**target)
            elif operation == "rename":
                assert title is not None
                await self.surface_controller.rename(**target, title=title)
            else:
                await self.surface_controller.new_terminal_right(**target)
        except SurfaceActionError:
            await self._error(request_id, "host_rejected", "CMUX rejected surface action")
            return
        result: dict[str, object] = {**target, "action": operation}
        if title is not None:
            result["title"] = title
        await self._write_client(
            _encode_rpc_frame(
                {
                    "id": request_id,
                    "ok": True,
                    "result": result,
                },
            )[4:],
        )

    @staticmethod
    def _authorization_includes_target(
        authorization: dict[str, object],
        target: dict[str, str],
    ) -> bool:
        result = authorization.get("result")
        if not isinstance(result, dict):
            return False
        workspaces = result.get("workspaces")
        if not isinstance(workspaces, list):
            return False
        for workspace in workspaces:
            if not isinstance(workspace, dict):
                continue
            try:
                workspace_matches = (
                    _canonical_uuid(workspace.get("id")) == target["workspace_id"]
                    and _canonical_uuid(workspace.get("window_id")) == target["window_id"]
                )
            except SurfaceActionError:
                continue
            if not workspace_matches:
                continue
            terminals = workspace.get("terminals")
            if not isinstance(terminals, list):
                return False
            for terminal in terminals:
                if not isinstance(terminal, dict):
                    continue
                try:
                    if _canonical_uuid(terminal.get("id")) == target["surface_id"]:
                        return True
                except SurfaceActionError:
                    continue
            return False
        return False

    async def _error(self, request_id: object, code: str, message: str) -> None:
        await self._write_client(
            _encode_rpc_frame(
                {
                    "id": request_id,
                    "ok": False,
                    "error": {"code": code, "message": message},
                },
            )[4:],
        )

    async def _write_client(self, frame: bytes) -> None:
        async with self.client_write_lock:
            self.client_writer.write(_encode_rpc_frame(frame))
            await self.client_writer.drain()

    async def _write_upstream(self, frame: bytes) -> None:
        async with self.upstream_write_lock:
            self.upstream_writer.write(_encode_rpc_frame(frame))
            await self.upstream_writer.drain()




class PairingGateway:
    def __init__(
        self,
        authority: GatewayAuthority,
        *,
        allowed_peers: set[str],
        upstream_host: str,
        upstream_port: int,
        surface_controller: SurfaceController,
    ) -> None:
        self.authority = authority
        self.allowed_peers = {str(ipaddress.ip_address(value)) for value in allowed_peers}
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.surface_controller = surface_controller

    async def handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        peer_ip = str(ipaddress.ip_address(peer[0])) if peer else ""
        if peer_ip not in self.allowed_peers:
            writer.close()
            await writer.wait_closed()
            return
        challenge = secrets.token_bytes(32)
        upstream_writer: asyncio.StreamWriter | None = None
        handshake_complete = False
        try:
            await _write_json(
                writer,
                {
                    "version": PROTOCOL_VERSION,
                    "challenge": _b64encode(challenge),
                },
            )
            request = await _read_json(reader)
            if request.get("version") != PROTOCOL_VERSION:
                raise ValueError("unsupported gateway protocol")
            mode = request.get("mode")
            pending_credential: tuple[str, bytes] | None = None
            if mode == "pair":
                pin = request.get("pin")
                if not isinstance(pin, str):
                    raise ValueError("missing PIN")
                pending_credential = self.authority.pair(pin)
                if pending_credential is None:
                    await _write_json(writer, {"ok": False, "error": "authentication_failed"})
                    return
                client_id, secret = pending_credential
                response = {
                    "ok": True,
                    "client_id": client_id,
                    "secret": _b64encode(secret),
                    "capabilities": [
                        GATEWAY_SURFACE_CLOSE_CAPABILITY,
                        GATEWAY_SURFACE_ACTIONS_CAPABILITY,
                        GATEWAY_SURFACE_RENAME_CAPABILITY,
                    ],
                }
            elif mode == "resume":
                client_id = request.get("client_id")
                proof_text = request.get("proof")
                if not isinstance(client_id, str) or not isinstance(proof_text, str):
                    raise ValueError("invalid resume proof")
                proof = _b64decode(proof_text, 32)
                if not self.authority.resume(client_id, challenge, proof):
                    await _write_json(writer, {"ok": False, "error": "authentication_failed"})
                    return
                response = {
                    "ok": True,
                    "capabilities": [
                        GATEWAY_SURFACE_CLOSE_CAPABILITY,
                        GATEWAY_SURFACE_ACTIONS_CAPABILITY,
                        GATEWAY_SURFACE_RENAME_CAPABILITY,
                    ],
                }
            else:
                raise ValueError("invalid handshake mode")
            try:
                upstream_reader, upstream_writer = await asyncio.open_connection(
                    self.upstream_host,
                    self.upstream_port,
                )
            except OSError:
                await _write_json(writer, {"ok": False, "error": "upstream_unavailable"})
                return
            if pending_credential is not None:
                self.authority.commit_pair(*pending_credential)
            await _write_json(writer, response)
            handshake_complete = True
            await AuthorizedMobileProxy(
                client_reader=reader,
                client_writer=writer,
                upstream_reader=upstream_reader,
                upstream_writer=upstream_writer,
                surface_controller=self.surface_controller,
            ).run()
        except (asyncio.TimeoutError, OSError, ValueError, json.JSONDecodeError):
            if not handshake_complete and not writer.is_closing():
                try:
                    await _write_json(writer, {"ok": False, "error": "authentication_failed"})
                except (ConnectionError, OSError):
                    pass
        finally:
            if upstream_writer is not None:
                upstream_writer.close()
                try:
                    await upstream_writer.wait_closed()
                except (ConnectionError, OSError):
                    pass
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass


async def _handle_control(
    authority: GatewayAuthority,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    try:
        request = await _read_json(reader)
        command = request.get("command")
        if command == "rotate":
            pin, expires = authority.rotate_pin()
            response = {"ok": True, "pin": pin, "expires_in_seconds": expires}
        elif command == "revoke":
            authority.revoke()
            response = {"ok": True, "revoked": True}
        elif command == "status":
            response = {"ok": True, **authority.status()}
        else:
            response = {"ok": False, "error": "invalid_command"}
        await _write_json(writer, response)
    finally:
        writer.close()
        await writer.wait_closed()


def default_control_socket() -> Path:
    return Path.home() / "Library/Application Support/CMUX Android Connector/gateway.sock"


async def serve(args: argparse.Namespace) -> None:
    control_socket = Path(args.control_socket).expanduser()
    control_socket.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(control_socket.parent, 0o700)
    authority = GatewayAuthority(KeychainCredentialStore())
    gateway = PairingGateway(
        authority,
        allowed_peers={args.allowed_peer_v4, args.allowed_peer_v6},
        upstream_host=args.upstream_host,
        upstream_port=args.upstream_port,
        surface_controller=CmuxCLISurfaceController(args.cmux_cli),
    )
    servers = []
    try:
        for host in (args.listen_v4, args.listen_v6):
            servers.append(
                await asyncio.start_server(
                    gateway.handle_client,
                    host=host,
                    port=args.port,
                    reuse_address=False,
                ),
            )
        if control_socket.exists():
            control_socket.unlink()
        control_server = await asyncio.start_unix_server(
            lambda reader, writer: _handle_control(authority, reader, writer),
            path=str(control_socket),
        )
        os.chmod(control_socket, stat.S_IRUSR | stat.S_IWUSR)
        servers.append(control_server)
    except BaseException:
        for server in servers:
            server.close()
        await asyncio.gather(*(server.wait_closed() for server in servers))
        raise
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)
    try:
        await stop.wait()
    finally:
        for server in servers:
            server.close()
        await asyncio.gather(*(server.wait_closed() for server in servers))
        control_socket.unlink(missing_ok=True)


async def control(command: str, control_socket: Path) -> dict[str, object]:
    reader, writer = await asyncio.open_unix_connection(str(control_socket))
    await _write_json(writer, {"command": command})
    response = await _read_json(reader)
    writer.close()
    await writer.wait_closed()
    return response


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    subparsers = result.add_subparsers(dest="command", required=True)
    serve_parser = subparsers.add_parser("serve")
    serve_parser.add_argument("--listen-v4", required=True)
    serve_parser.add_argument("--listen-v6", required=True)
    serve_parser.add_argument("--allowed-peer-v4", required=True)
    serve_parser.add_argument("--allowed-peer-v6", required=True)
    serve_parser.add_argument("--port", type=int, default=DEFAULT_GATEWAY_PORT)
    serve_parser.add_argument("--upstream-host", default="127.0.0.1")
    serve_parser.add_argument("--upstream-port", type=int, default=DEFAULT_UPSTREAM_PORT)
    serve_parser.add_argument("--control-socket", default=str(default_control_socket()))
    serve_parser.add_argument("--cmux-cli", default=DEFAULT_CMUX_CLI)
    for command in ("rotate", "revoke", "status"):
        command_parser = subparsers.add_parser(command)
        command_parser.add_argument("--control-socket", default=str(default_control_socket()))
    return result


def main() -> int:
    args = parser().parse_args()
    if args.command == "serve":
        for value in (args.listen_v4, args.listen_v6, args.allowed_peer_v4, args.allowed_peer_v6):
            ipaddress.ip_address(value)
        if args.port not in range(1, 65536) or args.upstream_port not in range(1, 65536):
            raise SystemExit("ports must be between 1 and 65535")
        if not Path(args.cmux_cli).is_file() or not os.access(args.cmux_cli, os.X_OK):
            raise SystemExit("cmux CLI must be an executable file")
        asyncio.run(serve(args))
        return 0
    try:
        response = asyncio.run(control(args.command, Path(args.control_socket).expanduser()))
    except (ConnectionError, FileNotFoundError, OSError):
        print("CMUX pairing gateway is not running.", file=sys.stderr)
        return 69
    if not response.get("ok"):
        print("Gateway command failed.", file=sys.stderr)
        return 1
    if args.command == "rotate":
        print(f"One-time CMUX pairing PIN: {response['pin']}")
        print(f"Expires in {response['expires_in_seconds']} seconds and is consumed after one use.")
    elif args.command == "revoke":
        print("Revoked the paired phone. Generate a new one-time PIN before pairing again.")
    else:
        print(json.dumps(response, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
