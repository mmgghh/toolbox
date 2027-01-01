"""SSH helpers: SOCKS tunnels (single and chained) and an rsync wrapper.

These are thin, predictable wrappers around the system ``ssh`` and ``rsync``
binaries -- not an SSH implementation. Passwords, when used at all, are handed
to ``sshpass`` through an owner-only file under the user's runtime directory
and removed when the command exits.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import closing, suppress
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional, Union

import click

from pytoolbox.core import clipboard, console, paths, rsync
from pytoolbox.core.options import (
    CONTEXT_SETTINGS,
    AliasedGroup,
    RsyncTargetType,
    dry_run_option,
    json_option,
    verbose_option,
    version_option,
    yes_option,
)
from pytoolbox.ssh import command, hosts, knownhosts, remote, session, store
from pytoolbox.ssh.hosts import (  # noqa: F401 - re-exported for backwards compatibility
    SERVER_SPEC_RE,
    Server,
    load_server_conf,
    parse_server,
    resolve_server,
)

#: Endpoint used to verify that the proxy actually reaches the internet.
#: Returns HTTP 204 with an empty body, so the check is fast and cheap.
DEFAULT_CHECK_URL = "https://www.gstatic.com/generate_204"

#: How often ``--reconnect`` re-tests the proxy.
HEALTH_INTERVAL_SECONDS = 15

#: Seconds to wait for ssh to establish a listener before declaring failure.
STARTUP_TIMEOUT_SECONDS = 20

#: A backgrounded ssh captures its output, so a stalled connect would hang
#: with nothing on screen. Bound it; the user's own -o wins if they set one.
CONNECT_TIMEOUT_SECONDS = 15


# ═══════════════════════════════════════════════════════════════════
# Ports and health checks
# ═══════════════════════════════════════════════════════════════════


def port_is_free(port: int, host: str = "127.0.0.1") -> bool:
    """Whether a local TCP port can be bound.

    Binding is the right test: ``connect()`` only proves nobody is *accepting*
    connections, which is also true for a port held by a socket in TIME_WAIT.
    """
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def port_is_listening(port: int, host: str = "127.0.0.1", timeout: float = 1.0) -> bool:
    """Whether something accepts TCP connections on ``host:port``."""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def check_socks5_proxy(host: str, port: int, address: str = DEFAULT_CHECK_URL) -> bool:
    """Whether a SOCKS5 proxy at ``host:port`` can reach ``address``."""
    try:
        import requests
    except ImportError:  # pragma: no cover - requests is a hard dependency
        return port_is_listening(port, host)

    proxy = f"socks5h://{host}:{port}"
    try:
        response = requests.get(
            address, timeout=10, proxies={"http": proxy, "https": proxy}
        )
    except Exception as exc:  # noqa: BLE001 - any failure means "not reachable"
        if "Missing dependencies for SOCKS support" in str(exc):
            raise click.ClickException(
                "SOCKS proxy support needs PySocks. Install it with `pip install 'requests[socks]'`."
            ) from exc
        return False
    return response.status_code < 400


# ═══════════════════════════════════════════════════════════════════
# Tunnel processes
# ═══════════════════════════════════════════════════════════════════


def tunnels_dir() -> Path:
    """Directory holding one state file per running tunnel."""
    return paths.ensure_dir(paths.runtime_dir() / "tunnels", private=True)


def _state_path(name: str) -> Path:
    return tunnels_dir() / f"{name}.json"


def save_state(name: str, payload: dict) -> Path:
    """Record a running tunnel so ``pyssh status``/``stop`` can find it."""
    path = _state_path(name)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def load_states() -> list[dict]:
    """Return the state of every recorded tunnel, dropping stale entries."""
    states: list[dict] = []
    for path in sorted(tunnels_dir().glob("*.json")):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        state["_file"] = str(path)
        if not state_is_alive(state):
            path.unlink(missing_ok=True)
            continue
        states.append(state)
    return states


def _windows_pid_alive(pid: int) -> bool:
    """Whether ``pid`` is running on Windows without os.kill's terminate semantics."""
    import ctypes
    from ctypes import wintypes

    process_query_limited_information = 0x1000
    still_active = 259
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(process_query_limited_information, False, pid)
    if not handle:
        return False
    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return False
        return exit_code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def pid_alive(pids: Sequence[int]) -> bool:
    """Whether any of ``pids`` is still running."""
    for pid in pids:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        if os.name == "nt":
            if _windows_pid_alive(pid):
                return True
            continue
        try:
            os.kill(pid, 0)
        except (OSError, ValueError, TypeError):
            continue
        return True
    return False


def state_is_alive(state: dict) -> bool:
    """Whether a recorded session is still running.

    A control socket is authoritative -- ``ssh -O check`` asks the master
    itself. PIDs are the fallback for Windows and for paths too long to hold a
    Unix socket.
    """
    control = state.get("control")
    destination = state.get("destination")
    if control and destination:
        return session.master_alive(Path(control), destination)
    return pid_alive(state.get("pids", []))


def terminate(pids: Sequence[int], timeout: float = 5.0) -> int:
    """Terminate processes gracefully, escalating to SIGKILL. Returns count killed."""
    killed = 0
    for pid in pids:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            continue
        with suppress(OSError):
            os.kill(pid, signal.SIGTERM)
            killed += 1
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and pid_alive(pids):
        time.sleep(0.2)
    for pid in pids:
        with suppress(OSError, TypeError, ValueError):
            os.kill(int(pid), signal.SIGKILL)
    return killed


def _require(binary: str, hint: str) -> None:
    if shutil.which(binary) is None:
        raise click.ClickException(f"`{binary}` was not found on PATH. {hint}")


def _password_file(password: Optional[str], slot: str) -> Optional[Path]:
    """Write a password to an owner-only file for sshpass, or return None."""
    if not password:
        return None
    _require(
        "sshpass",
        "Password authentication needs sshpass (Debian/Ubuntu: `sudo apt install sshpass`, "
        "Termux: `pkg install sshpass`). Alternatively use key authentication with --identity.",
    )
    path = paths.runtime_dir() / f"pyssh-{slot}-{os.getpid()}.pass"
    return paths.write_private_file(path, password)


def apply_stored_secret(target: hosts.Target) -> hosts.Target:
    """Attach a stored password to a target that has none of its own.

    Only config names are looked up: an inline ``user@host`` spec names a
    connection directly, and is not a key in the store.
    """
    if target.password or not target.is_config_name:
        return target
    return target.with_password(store.get_secret(target.spec))


def _target_endpoint(target: hosts.Target) -> tuple[str, int]:
    """The host and port a target actually connects to.

    A config name is resolved through ``ssh -G``; an inline spec carries its
    own. known_hosts keys its entries by this pair rather than by the name the
    user typed, so anything that names a key back to the user must use it.
    """
    if target.is_config_name:
        resolved = hosts.resolve_config(target.spec)
        if resolved is None:
            return target.spec, 22
        return resolved.hostname, resolved.port
    _, _, host = target.spec.partition("@")
    return host, target.port or 22


def _guard_host_key(target: hosts.Target) -> None:
    """Refuse to hand a password to a host we cannot identify.

    Only password authentication is guarded: with a key, ssh's own host-key
    prompting already works, and there is no secret to leak to an impostor.
    """
    if not target.password:
        return
    host, port = _target_endpoint(target)
    knownhosts.require_known(target.spec, host, port)


def _wait_for_listeners(listeners: Sequence[tuple[str, int]], timeout: float) -> None:
    """Block until every local listener accepts connections."""
    deadline = time.monotonic() + timeout
    for host, port in listeners:
        probe_host = "127.0.0.1" if host == "0.0.0.0" else host
        while not port_is_listening(port, probe_host):
            if time.monotonic() > deadline:
                raise click.ClickException(
                    f"Timed out waiting for the forward to listen on port {port}."
                )
            time.sleep(0.3)


def _open_background_session(
    target: hosts.Target,
    forwards: Sequence[str],
    listeners: Sequence[tuple[str, int]],
    name: str,
    kind: str,
    identity: Optional[str],
    ssh_options: Sequence[str],
    verbose: int,
) -> Optional[dict]:
    """Start a backgrounded ssh and record it, returning the saved state.

    ``ssh -f`` returns only after authentication and after every remote
    forward is up, so a non-zero exit is an authoritative failure -- including
    for ``-R``, whose listener lives where no local probe can reach it.

    Returns ``None``, saving nothing, when there is no control socket:
    ``ssh -f`` forks and never reports the daemon's pid, so without a socket
    there is no pid and no handle for a later ``pyssh status``/``stop`` to act
    on -- a state with neither would just be pruned the moment it is read.
    """
    socket_path = session.control_path(name)
    password_file = _password_file(target.password, "c")
    try:
        cmd = build_ssh_command(
            target,
            [*forwards, *command.background_args(socket_path)],
            identity=identity,
            password_file=password_file,
            extra_opts=[f"ConnectTimeout={CONNECT_TIMEOUT_SECONDS}", *ssh_options],
            strict_host_keys=bool(target.password),
        )
        completed = session.run_background(cmd, verbose)
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)

    if completed.returncode != 0:
        endpoint_host, endpoint_port = _target_endpoint(target)
        hint = knownhosts.failure_hint(
            completed.stderr, target.spec, endpoint_host, port=endpoint_port
        )
        detail = completed.stderr.strip() or f"ssh exited with code {completed.returncode}"
        raise click.ClickException(f"{detail}\n{hint}" if hint else detail)

    _wait_for_listeners(listeners, STARTUP_TIMEOUT_SECONDS)

    if socket_path is None:
        console.warn(
            "This connection has no control socket (unsupported on Windows, or "
            "the runtime path would be too long), so pyssh cannot track it with "
            "`pyssh status` or `pyssh stop`. It is running in the background "
            "regardless -- you will need to stop it yourself."
        )
        return None

    pid = session.master_pid(socket_path, target.spec)
    state = {
        "kind": kind,
        "pids": [pid] if pid else [],
        "control": str(socket_path),
        "destination": target.spec,
        "forwards": list(forwards),
        "server": str(target),
        "started_at": time.time(),
    }
    save_state(name, state)
    return state


def build_ssh_command(
    server: Union[Server, hosts.Target],
    forward_args: Sequence[str],
    identity: Optional[str] = None,
    password_file: Optional[Path] = None,
    extra_opts: Sequence[str] = (),
    keepalive: bool = True,
    no_command: bool = True,
    strict_host_keys: bool = False,
) -> list[str]:
    """Assemble the ssh command line for a tunnel or a session.

    A target built from an ssh config name carries no port, so no ``-p`` is
    emitted and the config's own ``Port`` survives.
    """
    target = server if isinstance(server, hosts.Target) else hosts.Target.from_server(server)
    cmd: list[str] = ["ssh"]
    if no_command:
        cmd.append("-N")
    cmd.extend(forward_args)
    if target.port is not None:
        cmd += ["-p", str(target.port)]
    if keepalive:
        # Without these a dropped link leaves the tunnel silently dead.
        cmd[1:1] = [
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
        ]
    if identity:
        cmd[1:1] = ["-i", str(Path(identity).expanduser())]
    for opt in extra_opts:
        cmd[1:1] = ["-o", opt]
    if password_file is not None:
        # sshpass answers the password prompt and nothing else, so a host-key
        # prompt would hang. Every caller with a real known_hosts entry to
        # check verifies the key up front and asks for strictness here;
        # double-tunnel's second hop is the one exception (see its call site).
        policy = "yes" if strict_host_keys else "accept-new"
        cmd[1:1] = ["-o", f"StrictHostKeyChecking={policy}"]
    # ``--`` ends option parsing. Without it a destination beginning with ``-`` is read
    # by ssh as an option, and whatever follows becomes the host -- which is how
    # -oProxyCommand=... turns into remote code execution on the commands that append a
    # remote command. Nothing may be appended after the destination but that command.
    cmd += ["--", target.spec]
    if password_file is not None:
        cmd = ["sshpass", "-f", str(password_file)] + cmd
    return cmd


def _wait_for_listener(port: int, host: str, process: subprocess.Popen, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    probe_host = "127.0.0.1" if host == "0.0.0.0" else host
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise click.ClickException(
                f"ssh exited with code {process.returncode} before the tunnel came up. "
                "Run with -v to see ssh's own output."
            )
        if port_is_listening(port, probe_host):
            return
        time.sleep(0.3)
    raise click.ClickException(f"Timed out waiting for the tunnel to listen on port {port}.")


class TunnelSession:
    """Owns the ssh child processes for a tunnel and cleans them up on exit."""

    def __init__(self, name: str, verbose: int = 0) -> None:
        self.name = name
        self.verbose = verbose
        self.processes: list[subprocess.Popen] = []
        self.secret_files: list[Path] = []

    def spawn(self, cmd: Sequence[str]) -> subprocess.Popen:
        """Start an ssh process, hiding its chatter unless ``-v`` was given."""
        console.info(f"$ {' '.join(cmd)}", self.verbose, threshold=1)
        stream = None if self.verbose else subprocess.DEVNULL
        try:
            process = subprocess.Popen(list(cmd), stdout=stream, stderr=stream)
        except OSError as exc:
            raise click.ClickException(f"Could not start ssh: {exc}") from exc
        self.processes.append(process)
        return process

    def track_secret(self, path: Optional[Path]) -> Optional[Path]:
        """Remember a password file so it gets shredded on cleanup."""
        if path is not None:
            self.secret_files.append(path)
        return path

    @property
    def pids(self) -> list[int]:
        """PIDs of the ssh processes started by this session."""
        return [process.pid for process in self.processes]

    def alive(self) -> bool:
        """Whether every child process is still running."""
        return bool(self.processes) and all(p.poll() is None for p in self.processes)

    def clear_secrets(self) -> None:
        """Delete the password files.

        Safe to call as soon as the tunnel is up: sshpass reads the file once,
        at authentication time, and never reopens it.
        """
        for path in self.secret_files:
            with suppress(OSError):
                path.unlink(missing_ok=True)
        self.secret_files.clear()

    def cleanup(self) -> None:
        """Kill the ssh processes, delete secrets and drop the state file."""
        for process in self.processes:
            if process.poll() is None:
                with suppress(OSError):
                    process.terminate()
        for process in self.processes:
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=5)
            if process.poll() is None:
                with suppress(OSError):
                    process.kill()
        self.processes.clear()
        self.clear_secrets()
        with suppress(OSError):
            _state_path(self.name).unlink(missing_ok=True)


def _serve_until_interrupt(
    session: TunnelSession,
    restart: Optional[callable],
    reconnect: bool,
    check_host: str,
    check_port_number: int,
    check_url: str,
    verbose: int,
) -> None:
    """Block until Ctrl-C, optionally re-establishing a dead tunnel."""
    console.echo("Press Ctrl-C to stop.", err=True)
    try:
        while True:
            time.sleep(1 if not reconnect else HEALTH_INTERVAL_SECONDS)
            if not reconnect:
                if not session.alive():
                    console.error("ssh exited; stopping.")
                    return
                continue
            healthy = session.alive() and check_socks5_proxy(check_host, check_port_number, check_url)
            if healthy:
                console.info("proxy healthy", verbose, threshold=2)
                continue
            console.warn(f"{check_url} is not reachable through the proxy; restarting the tunnel.")
            session.cleanup()
            time.sleep(1)
            if restart is not None:
                restart()
    except KeyboardInterrupt:
        console.echo("", err=True)
        console.info("stopping tunnel", verbose, threshold=0)


# ═══════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════


@click.group(cls=AliasedGroup, context_settings=CONTEXT_SETTINGS)
@version_option
def ssh_management() -> None:
    """SSH tunnels and transfers.

    \b
    Examples:
      pyssh tunnel -s user@vps.example.com -p 9998
      pyssh tunnel --server-conf ~/.config/pytoolbox/vps.conf --reconnect
      pyssh double-tunnel --server1 me@bridge:22 --server2 me@target:22
      pyssh sync -s ./site -d me@vps:/srv/site -p 22 --dry-run
      pyssh status
      pyssh stop --all
    """


def _tunnel_options(func):
    func = verbose_option(func)
    func = click.option(
        "--check-url",
        default=DEFAULT_CHECK_URL,
        show_default=True,
        help="URL used by --reconnect to verify the proxy really works.",
    )(func)
    func = click.option(
        "--reconnect",
        "reconnect",
        is_flag=True,
        help="Watch the proxy and rebuild the tunnel when it stops working.",
    )(func)
    func = click.option(
        "-b",
        "--background",
        is_flag=True,
        help="Return immediately, leaving the tunnel running (see `pyssh status`).",
    )(func)
    func = click.option(
        "-o",
        "--ssh-option",
        "ssh_options",
        multiple=True,
        help="Extra `ssh -o` option, repeatable (e.g. -o Compression=yes).",
    )(func)
    func = click.option(
        "-i",
        "--identity",
        type=click.Path(dir_okay=False),
        help="Private key file to authenticate with.",
    )(func)
    func = click.option(
        "--public",
        is_flag=True,
        help="Bind the SOCKS port to 0.0.0.0 so other devices on the LAN can use it.",
    )(func)
    return func


@ssh_management.command()
@click.option(
    "-s",
    "--server",
    help="Target as 'user@host', 'user@host:port' or 'user:password@host:port', "
    "or the name of a host in ~/.ssh/config.",
)
@click.option(
    "--server-conf",
    type=click.Path(exists=True, dir_okay=False, readable=True),
    help="File whose first non-comment line holds the server spec.",
)
@click.option(
    "-p",
    "--local-port",
    default=9998,
    show_default=True,
    type=click.IntRange(1, 65535),
    help="Local port the SOCKS5 proxy listens on.",
)
@_tunnel_options
def tunnel(
    server: Optional[str],
    server_conf: Optional[str],
    local_port: int,
    public: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    background: bool,
    reconnect: bool,
    check_url: str,
    verbose: int,
) -> None:
    """Open a SOCKS5 proxy through one remote server.

    \b
    Useful when your machine has restricted internet access but can reach a
    server that does not. Point your browser or shell at
    socks5://localhost:<local-port> afterwards.

    \b
    Examples:
      pyssh tunnel -s me@vps.example.com -p 9998
      pyssh tunnel -s me@vps.example.com -i ~/.ssh/id_ed25519 --background
      pyssh tunnel --server-conf ~/vps.conf --reconnect --public
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    target = apply_stored_secret(hosts.resolve_connection(server, server_conf, "-s/--server"))
    _guard_host_key(target)
    bind_host = "0.0.0.0" if public else "127.0.0.1"

    if not port_is_free(local_port, bind_host):
        raise click.ClickException(
            f"Local port {local_port} is already in use. Pick another with -p, "
            "or run `pyssh status` to see tunnels started by pyssh."
        )

    session = TunnelSession(name=f"tunnel-{local_port}", verbose=verbose)

    def start() -> None:
        password_file = session.track_secret(_password_file(target.password, "t"))
        cmd = build_ssh_command(
            target,
            ["-D", f"{bind_host}:{local_port}"],
            identity=identity,
            password_file=password_file,
            extra_opts=ssh_options,
            strict_host_keys=bool(target.password),
        )
        process = session.spawn(cmd)
        _wait_for_listener(local_port, bind_host, process, STARTUP_TIMEOUT_SECONDS)
        save_state(
            session.name,
            {
                "kind": "tunnel",
                "pids": session.pids,
                "socks_port": local_port,
                "bind": bind_host,
                "server": str(target),
                "started_at": time.time(),
            },
        )
        # The password has been consumed by sshpass at this point; nothing
        # reopens the file, so it should not outlive the handshake.
        session.clear_secrets()

    detached = False
    try:
        start()
        console.success(f"SOCKS5 proxy ready on socks5://{bind_host}:{local_port}", verbose)
        if background:
            console.echo(f"Running in the background (pids: {', '.join(map(str, session.pids))}).", err=True)
            console.echo(f"Stop it with: pyssh stop {session.name}", err=True)
            detached = True
            return
        _serve_until_interrupt(
            session, start, reconnect, "127.0.0.1", local_port, check_url, verbose
        )
    finally:
        session.clear_secrets()
        if not detached:
            session.cleanup()


def _second_hop_address(target: hosts.Target) -> hosts.Server:
    """Where hop 1 should forward to, and who hop 2 logs in as.

    An inline spec already says. A config name does not, so ssh is asked --
    the first hop needs a real address and port to build its ``-L``.
    """
    if not target.is_config_name:
        user, _, host = target.spec.partition("@")
        return Server(user=user, host=host, port=target.port or 22, password=target.password)
    resolved = hosts.resolve_config(target.spec)
    if resolved is None or not resolved.user:
        raise click.ClickException(
            f"Could not work out where {target.spec!r} points. Add it to ~/.ssh/config "
            "with a HostName and a User, or pass --server2 as 'user@host:port'."
        )
    return Server(
        user=resolved.user,
        host=resolved.hostname,
        port=resolved.port,
        password=target.password,
    )


@ssh_management.command("double-tunnel")
@click.option(
    "--server1",
    help="First hop, as 'user[:password]@host[:port]', or an ~/.ssh/config host name.",
)
@click.option(
    "--server2",
    help="Second hop, as 'user[:password]@host[:port]', or an ~/.ssh/config host name.",
)
@click.option(
    "--server1-conf",
    type=click.Path(exists=True, dir_okay=False, readable=True),
    help="File holding the first hop's server spec.",
)
@click.option(
    "--server2-conf",
    type=click.Path(exists=True, dir_okay=False, readable=True),
    help="File holding the second hop's server spec.",
)
@click.option(
    "--lp1",
    default=9998,
    show_default=True,
    type=click.IntRange(1, 65535),
    help="Local port forwarded to server 2's SSH port.",
)
@click.option(
    "--lp2",
    default=9999,
    show_default=True,
    type=click.IntRange(1, 65535),
    help="Local port the SOCKS5 proxy listens on.",
)
@_tunnel_options
def double_tunnel(
    server1: Optional[str],
    server2: Optional[str],
    server1_conf: Optional[str],
    server2_conf: Optional[str],
    lp1: int,
    lp2: int,
    public: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    background: bool,
    reconnect: bool,
    check_url: str,
    verbose: int,
) -> None:
    """Open a SOCKS5 proxy to server 2, reached through server 1.

    \b
    For the case where your machine can reach server 1 but not server 2, and
    only server 2 has unrestricted access. Traffic then flows
    you -> server1 -> server2 -> internet, exposed as socks5://localhost:<lp2>.

    \b
    Examples:
      pyssh double-tunnel --server1 me@bridge.example.com:22 \\
                          --server2 me@target.example.com:22 --lp1 9998 --lp2 9999
      pyssh double-tunnel --server1 bridge --server2 target --background
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    first = apply_stored_secret(hosts.resolve_connection(server1, server1_conf, "--server1"))
    second = apply_stored_secret(hosts.resolve_connection(server2, server2_conf, "--server2"))
    _guard_host_key(first)
    _guard_host_key(second)
    second_address = _second_hop_address(second)
    bind_host = "0.0.0.0" if public else "127.0.0.1"

    for port in (lp1, lp2):
        if not port_is_free(port, "127.0.0.1" if port == lp1 else bind_host):
            raise click.ClickException(f"Local port {port} is already in use.")

    session = TunnelSession(name=f"double-{lp2}", verbose=verbose)

    def start() -> None:
        pass1 = session.track_secret(_password_file(first.password, "d1"))
        hop1 = build_ssh_command(
            first,
            ["-L", f"127.0.0.1:{lp1}:{second_address.host}:{second_address.port}"],
            identity=identity,
            password_file=pass1,
            extra_opts=ssh_options,
            strict_host_keys=bool(first.password),
        )
        process1 = session.spawn(hop1)
        _wait_for_listener(lp1, "127.0.0.1", process1, STARTUP_TIMEOUT_SECONDS)

        # Second hop dials the forwarded local port, so it always talks to localhost.
        via_local = Server(
            user=second_address.user,
            host="127.0.0.1",
            port=lp1,
            password=second_address.password,
        )
        pass2 = session.track_secret(_password_file(via_local.password, "d2"))
        hop2 = build_ssh_command(
            via_local,
            ["-D", f"{bind_host}:{lp2}"],
            identity=identity,
            password_file=pass2,
            extra_opts=ssh_options,
            # Hop 2's ssh connects to the loopback bridge (127.0.0.1:lp1), not
            # to `second` directly, so it has no known_hosts entry of its own
            # to check strictly -- `_guard_host_key(second)` above already
            # verified the real remote key before any password left this
            # machine. Keep accept-new here so the bridge's synthetic address
            # doesn't get pinned into known_hosts as a side effect.
            strict_host_keys=False,
        )
        process2 = session.spawn(hop2)
        _wait_for_listener(lp2, bind_host, process2, STARTUP_TIMEOUT_SECONDS)
        save_state(
            session.name,
            {
                "kind": "double-tunnel",
                "pids": session.pids,
                "socks_port": lp2,
                "bridge_port": lp1,
                "bind": bind_host,
                "server": f"{first} -> {second}",
                "started_at": time.time(),
            },
        )
        session.clear_secrets()

    detached = False
    try:
        start()
        console.success(f"SOCKS5 proxy ready on socks5://{bind_host}:{lp2}", verbose)
        if background:
            console.echo(f"Running in the background (pids: {', '.join(map(str, session.pids))}).", err=True)
            console.echo(f"Stop it with: pyssh stop {session.name}", err=True)
            detached = True
            return
        _serve_until_interrupt(session, start, reconnect, "127.0.0.1", lp2, check_url, verbose)
    finally:
        session.clear_secrets()
        if not detached:
            session.cleanup()


#: ``[user[:password]@]host[:port]:path``. Anything without ``host:`` -- a
#: local path -- is handed to rsync untouched.
RSYNC_TARGET_RE = re.compile(
    r"^(?:(?P<user>[^@:/]+)(?::(?P<password>[^@]*))?@)?"
    r"(?P<host>[^@:/]+)(?::(?P<port>\d+))?:(?P<path>.*)$"
)

RSYNC_EPILOG = """\
\b
Patterns are globs, not regex:
  *      any characters, stops at /
  **     any characters, crosses /
  ?      one character, not /
  [a-z]  character class
  foo/   directories only

\b
A pattern with no slash matches the basename at any depth, so '*.jpg'
finds photos/2024/a.jpg. A pattern containing a slash is matched from
the transfer root, and a leading / anchors it there.

\b
Excludes are always applied before matches, whatever order you type
them in, so -e node_modules --match '*.js' skips node_modules. {a,b}
is expanded for you; rsync itself cannot, and would match nothing.
Use --raw-patterns for verbatim rsync semantics.
"""


@dataclass(frozen=True)
class ParsedRsyncTarget:
    """One side of a sync, split into what rsync and ssh each need."""

    target: str
    host: Optional[str] = None
    user: Optional[str] = None
    port: Optional[int] = None
    password: Optional[str] = None
    path: str = ""

    @property
    def is_remote(self) -> bool:
        return self.host is not None


def parse_rsync_target(spec: str) -> ParsedRsyncTarget:
    """Parse ``[user[:password]@]host[:port]:path`` or a local path.

    ``.ssh/config`` host names are simply hosts with no ``@`` or port; their
    path is still required, and ssh resolves the rest from the config.
    """
    if spec.startswith("rsync://"):
        # rsync daemon URLs are not SSH targets; leave them to rsync.
        return ParsedRsyncTarget(target=spec, path=spec)
    match = RSYNC_TARGET_RE.match(spec)
    if not match:
        return ParsedRsyncTarget(target=spec, path=spec)
    user = match.group("user")
    host = match.group("host")
    password = match.group("password") or None
    path = match.group("path")
    if not path:
        raise click.ClickException(
            f"Remote target {spec!r} has no path after ':' (use host:/path or host:./path)."
        )
    port_text = match.group("port")
    port = None
    if port_text is not None:
        port = int(port_text)
        if not 1 <= port <= 65535:
            raise click.ClickException(
                f"Invalid SSH port {port_text!r} in {spec!r}; expected 1-65535."
            )
    target = f"{user}@{host}:{path}" if user else f"{host}:{path}"
    return ParsedRsyncTarget(
        target=target,
        host=host,
        user=user,
        port=port,
        password=password,
        path=path,
    )


def split_rsync_target(spec: str) -> tuple[str, Optional[str]]:
    """Return the rsync-visible target and any inline password.

    Explicit ports are stripped from the target because rsync has no port
    syntax; the caller passes them to ssh via ``-p``.
    """
    parsed = parse_rsync_target(spec)
    return parsed.target, parsed.password


#: Kept for the TUI path completer, which only needs the host prefix.
RSYNC_HOST_RE = re.compile(r"^(?:(?P<user>[^@:/]+)(?::[^@]*)?@)?(?P<host>[^@:/]+):(?!/{2})")


#: Characters that make a source a glob rather than a literal path.
_GLOB_CHARS_RE = re.compile(r"[*?[]")


def _expand_local_glob(spec: str) -> list[str]:
    """Expand a local glob source to the paths it matches.

    A remote spec is left untouched -- rsync (or the remote shell) resolves
    those, not a local `glob.glob`. A literal path with no glob metacharacters
    is also left untouched, even if it doesn't exist: rsync gives a clearer
    error about that than pyssh would.
    """
    if rsync_host_of(spec) is not None or not _GLOB_CHARS_RE.search(spec):
        return [spec]
    matches = sorted(glob.glob(os.path.expanduser(spec)))
    if not matches:
        raise click.ClickException(f"{spec!r} matched no files.")
    return matches


def rsync_host_of(spec: str) -> Optional[str]:
    """The host an rsync target refers to, or ``None`` for a local path."""
    return parse_rsync_target(spec).host


def _sync_known_endpoint(
    target: ParsedRsyncTarget,
    explicit_port: Optional[int],
    ssh_options: Sequence[str] = (),
) -> tuple[str, int]:
    """Resolve the hostname and port known_hosts should be checked against."""
    port = target.port if target.port is not None else explicit_port
    if target.host:
        # Even with an explicit user, the host part may be an ssh config alias
        # (user@prod). ssh -G also sees -o options such as Port=2222.
        resolved = hosts.resolve_config(target.host, ssh_options)
        if resolved is not None:
            return resolved.hostname, port if port is not None else resolved.port
    return target.host or "", port if port is not None else 22


def _rsync_ssh_command(
    ssh_port: Optional[int],
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    password: Optional[str],
) -> str:
    """Build the ``-e`` transport rsync should use, as one shell-quoted string.

    No ``-p`` is emitted when no port was given, so a ``Port`` in an ssh config
    host entry is not overridden by a hard-coded 22.
    """
    parts = ["ssh"]
    if ssh_port is not None:
        parts += ["-p", str(ssh_port)]
    if identity:
        parts += ["-i", str(Path(identity).expanduser())]
    for option in ssh_options:
        parts += ["-o", option]
    if password:
        # The caller has already checked known_hosts (see sync), so a
        # mismatch here is refused rather than silently trusted on first contact.
        parts += ["-o", "StrictHostKeyChecking=yes"]
    return shlex.join(parts)


def _run_rsync(
    cmd: list[str], password: Optional[str], verbose: int, capture: bool = False
) -> Union[str, bytes]:
    """Run a built rsync command, feeding sshpass a password file when needed."""
    password_file = None
    if password:
        password_file = _password_file(password, "rsync")
        cmd = ["sshpass", "-f", str(password_file)] + cmd

    console.info(f"$ {' '.join(cmd)}", verbose, threshold=1 if capture else 0)
    try:
        if capture:
            result = subprocess.run(cmd, check=False, capture_output=True)
        else:
            result = subprocess.run(cmd, check=False)
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)
    if result.returncode != 0:
        detail = ""
        if capture and getattr(result, "stderr", b""):
            detail = f" {result.stderr.decode('utf-8', 'replace').strip()}"
        raise click.ClickException(f"rsync exited with code {result.returncode}.{detail}")
    return getattr(result, "stdout", b"") if capture else ""


@dataclass(frozen=True)
class TwoWayPlan:
    """What two dry-run rsync passes found on each side."""

    push_updates: tuple[str, ...] = ()
    pull_updates: tuple[str, ...] = ()
    source_only: tuple[str, ...] = ()
    destination_only: tuple[str, ...] = ()
    conflicts: tuple[str, ...] = ()


@dataclass(frozen=True)
class TwoWayActions:
    """The decided plan: transfers, deletions, skips and conflicts."""

    push: tuple[str, ...] = ()
    pull: tuple[str, ...] = ()
    delete_source: tuple[str, ...] = ()
    delete_destination: tuple[str, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()
    conflicts: tuple[str, ...] = ()
    pending: tuple[tuple[str, str], ...] = ()


def _build_two_way_plan(
    push_output: Union[str, bytes], pull_output: Union[str, bytes]
) -> TwoWayPlan:
    push = {item.path: item for item in rsync.parse_itemized_changes(push_output)}
    pull = {item.path: item for item in rsync.parse_itemized_changes(pull_output)}
    conflicts = tuple(sorted(set(push) & set(pull)))
    push_updates: list[str] = []
    source_only: list[str] = []
    for path in sorted(set(push) - set(pull)):
        (source_only if push[path].created else push_updates).append(path)
    pull_updates: list[str] = []
    destination_only: list[str] = []
    for path in sorted(set(pull) - set(push)):
        (destination_only if pull[path].created else pull_updates).append(path)
    return TwoWayPlan(
        push_updates=tuple(push_updates),
        pull_updates=tuple(pull_updates),
        source_only=tuple(source_only),
        destination_only=tuple(destination_only),
        conflicts=conflicts,
    )


def _resolve_two_way_plan(
    plan: TwoWayPlan,
    policy: str,
    ask: Optional[Callable[[str, str], str]],
) -> TwoWayActions:
    push = set(plan.push_updates)
    pull = set(plan.pull_updates)
    delete_source: list[str] = []
    delete_destination: list[str] = []
    skipped: list[tuple[str, str]] = []
    pending: list[tuple[str, str]] = []
    sides = (
        ("source", plan.source_only),
        ("destination", plan.destination_only),
    )
    for side, entries in sides:
        for path in entries:
            action = policy
            if action == "ask":
                if ask is None:
                    pending.append((side, path))
                    continue
                action = ask(side, path)
            if action == "copy":
                (push if side == "source" else pull).add(path)
            elif action == "delete":
                (delete_source if side == "source" else delete_destination).append(path)
            elif action == "skip":
                skipped.append((side, path))
    return TwoWayActions(
        push=tuple(sorted(push)),
        pull=tuple(sorted(pull)),
        delete_source=tuple(delete_source),
        delete_destination=tuple(delete_destination),
        skipped=tuple(skipped),
        conflicts=plan.conflicts,
        pending=tuple(pending),
    )


def _ask_missing_action(side: str, path: str) -> str:
    if not sys.stdin.isatty():
        raise click.ClickException(
            "Files exist on only one side. Use --missing copy, --missing delete, or "
            "--missing skip (or run in an interactive terminal to choose per file)."
        )
    other = "destination" if side == "source" else "source"
    answer = click.prompt(
        f"{path!r} exists only on the {side}. Choose: "
        f"[c] copy to {other}, [d] delete from {side}, [s] skip",
        type=click.Choice(["c", "d", "s"], case_sensitive=False),
        default="s",
        show_default=False,
        err=True,
    )
    return {"c": "copy", "d": "delete", "s": "skip"}[answer.lower()]


def _normalize_sync_root(target: str) -> str:
    return target if target.endswith("/") else f"{target}/"


def _safe_relative_path(item: str) -> Path:
    relative = Path(item)
    if relative.is_absolute() or ".." in relative.parts:
        raise click.ClickException(f"Refusing unsafe sync path {item!r}.")
    return relative


def _write_nul_list(path: Path, paths: Sequence[str]) -> None:
    data = bytearray()
    for item in paths:
        _safe_relative_path(item)
        # Leading "/" anchors the entry to the transfer root and stops rsync's
        # --files-from from treating "#..." or ";..." as comments.
        data += b"/" + item.encode("utf-8", "surrogateescape") + b"\0"
    path.write_bytes(bytes(data))


def _display_path(path: str) -> str:
    """Quote a path safely for terminal output, escaping control characters."""
    return repr(path)


def _print_two_way_plan(actions: TwoWayActions, dry_run: bool) -> None:
    prefix = "Would " if dry_run else ""
    lines: list[str] = []
    lines += [
        f"{prefix}copy source -> destination: {_display_path(path)}" for path in actions.push
    ]
    lines += [
        f"{prefix}copy destination -> source: {_display_path(path)}" for path in actions.pull
    ]
    lines += [
        f"{prefix}delete from source: {_display_path(path)}" for path in actions.delete_source
    ]
    lines += [
        f"{prefix}delete from destination: {_display_path(path)}"
        for path in actions.delete_destination
    ]
    lines += [
        f"{prefix}skip {side}-only file: {_display_path(path)}"
        for side, path in actions.skipped
    ]
    lines += [
        f"{prefix}ask about {side}-only file: {_display_path(path)} (copy or delete?)"
        for side, path in actions.pending
    ]
    lines += [
        f"{prefix}leave conflict unchanged: {_display_path(path)}"
        for path in actions.conflicts
    ]
    if not lines:
        console.result("Already in sync.")
        return
    for line in lines:
        console.result(line)


def _run_two_way_transfer(
    source_root: str,
    destination_root: str,
    paths: Sequence[str],
    base: rsync.RsyncOptions,
    password: Optional[str],
    verbose: int,
) -> None:
    if not paths:
        return
    with tempfile.TemporaryDirectory(prefix="pyssh-sync-") as tmp:
        list_path = Path(tmp) / "files"
        _write_nul_list(list_path, paths)
        options = replace(
            base,
            sources=(source_root,),
            destination=destination_root,
            delete=False,
            mirror=False,
            delete_missing_args=False,
            files_from=str(list_path),
            files_from_zero=True,
            exclude=(),
            match=(),
            gitignore=False,
            min_size=None,
            max_size=None,
            raw_patterns=False,
            out_format=None,
            dry_run=False,
        )
        _run_rsync(rsync.build_rsync_command(options), password, verbose)


def _run_two_way_deletions(
    destination_root: str,
    paths: Sequence[str],
    base: rsync.RsyncOptions,
    password: Optional[str],
    verbose: int,
) -> None:
    if not paths:
        return
    with tempfile.TemporaryDirectory(prefix="pyssh-sync-delete-") as tmp:
        empty = Path(tmp) / "empty"
        empty.mkdir()
        for item in paths:
            relative = _safe_relative_path(item)
            parent = relative.parent
            if parent.parts:
                (empty / parent).mkdir(parents=True, exist_ok=True)
        list_path = Path(tmp) / "delete"
        _write_nul_list(list_path, paths)
        options = replace(
            base,
            sources=(f"{empty}/",),
            destination=destination_root,
            delete=False,
            mirror=False,
            delete_missing_args=True,
            files_from=str(list_path),
            files_from_zero=True,
            exclude=(),
            match=(),
            gitignore=False,
            min_size=None,
            max_size=None,
            raw_patterns=False,
            checksum=False,
            size_only=False,
            out_format=None,
            dry_run=False,
        )
        _run_rsync(rsync.build_rsync_command(options), password, verbose)


@ssh_management.command("sync", epilog=RSYNC_EPILOG)
@click.option(
    "-s",
    "--source",
    required=True,
    multiple=True,
    type=RsyncTargetType(),
    help="Local path or glob, or '[user[:password]@]host[:port]:/remote/path'. "
    "A host from ~/.ssh/config works as 'host:/path' (its Port and User are used). "
    "Repeatable, to transfer several files or directories to one destination.",
)
@click.option(
    "-d",
    "--destination",
    required=True,
    prompt=True,
    type=RsyncTargetType(),
    help="Local path, or '[user[:password]@]host[:port]:/remote/path'. "
    "A host from ~/.ssh/config works as 'host:/path' (its Port and User are used).",
)
# ── mode ──
@click.option(
    "--two-way",
    "--bidirectional",
    "two_way",
    is_flag=True,
    help="Sync two directories both ways: newer files replace older ones, and "
    "files present on only one side are offered for copy/delete/skip. Needs "
    "exactly one source and one destination; contents are matched one-to-one.",
)
@click.option(
    "--missing",
    type=click.Choice(["ask", "copy", "delete", "skip"], case_sensitive=False),
    default="ask",
    show_default=True,
    help="What to do with files that exist on only one side in --two-way mode. "
    "'ask' prompts for each file; 'copy' sends it to the other side; 'delete' "
    "removes it from the side where it exists; 'skip' leaves it alone.",
)
# ── matching and filtering ──
@click.option(
    "--match",
    multiple=True,
    metavar="GLOB",
    help="Transfer only files matching GLOB, at any depth. Repeatable. Becomes "
    "rsync's --include '*/' --include GLOB --exclude '*' --prune-empty-dirs.",
)
@click.option(
    "-e",
    "--exclude",
    multiple=True,
    metavar="GLOB",
    help="Skip files matching GLOB. Repeatable, and applied before --match. "
    "Becomes rsync's --exclude.",
)
@click.option(
    "--match-from",
    type=click.Path(dir_okay=False),
    help="Read --match patterns from a file, one per line; '#' and ';' start a comment.",
)
@click.option(
    "--exclude-from",
    type=click.Path(dir_okay=False),
    help="Read --exclude patterns from a file, one per line; '#' and ';' start a comment.",
)
@click.option(
    "--gitignore",
    is_flag=True,
    help="Honour .gitignore files in the tree (rsync's --filter=':- .gitignore'). "
    "Does not exclude .git/ itself -- add -e '.git' if you want that too.",
)
@click.option(
    "--files-from",
    type=click.Path(dir_okay=False),
    help="Transfer exactly the paths listed in this file (rsync's --files-from). "
    "Cannot be combined with --match or --gitignore; listed directories are not "
    "recursed into.",
)
@click.option("--min-size", metavar="SIZE", help="Skip files smaller than SIZE, e.g. 1k.")
@click.option("--max-size", metavar="SIZE", help="Skip files larger than SIZE, e.g. 10m.")
@click.option(
    "--raw-patterns",
    is_flag=True,
    help="Pass patterns to rsync verbatim: no {a,b} expansion, no regex check.",
)
# ── safety ──
@click.option(
    "--delete",
    is_flag=True,
    help="Delete destination files missing from the source. Asks first.",
)
@click.option(
    "--mirror",
    is_flag=True,
    help="Make the destination identical to the source: rsync's --delete plus "
    "--delete-excluded. Asks first. With --match this deletes everything at the "
    "destination that does not match.",
)
@click.option(
    "--backup-dir",
    metavar="DIR",
    type=click.Path(file_okay=False),
    help="Move deleted and overwritten files here instead of losing them "
    "(rsync's --backup --backup-dir). A relative DIR is resolved against the "
    "destination directory.",
)
@click.option("--stats", is_flag=True, help="Print rsync's transfer summary at the end.")
# ── transport ──
@click.option(
    "-p",
    "--ssh-port",
    type=click.IntRange(1, 65535),
    help="SSH port of the remote side. Omit it to use ~/.ssh/config's Port (or 22).",
)
@click.option(
    "--identity",
    type=click.Path(dir_okay=False),
    help="Private key file to authenticate with.",
)
@click.option(
    "-o",
    "--ssh-option",
    "ssh_options",
    multiple=True,
    metavar="OPT",
    help="Extra 'ssh -o' option, repeatable. Example: -o ConnectTimeout=5.",
)
@click.option("--bwlimit", metavar="RATE", help="Cap the transfer rate, e.g. 500k or 1.5m.")
@click.option(
    "--no-compress",
    is_flag=True,
    help="Drop the 'z' from -azP. Worth it on a LAN, or for already-compressed data.",
)
@click.option(
    "--sudo",
    is_flag=True,
    help="Run rsync as root on the remote side (--rsync-path='sudo rsync'). "
    "Needs passwordless sudo there.",
)
# ── comparison ──
@click.option(
    "-i",
    "--ignore-existing",
    is_flag=True,
    help="Never touch files that already exist at the destination.",
)
@click.option(
    "--existing",
    is_flag=True,
    help="Update only files already at the destination; never create new ones.",
)
@click.option(
    "-c",
    "--checksum",
    is_flag=True,
    help="Compare by file contents rather than size and timestamp. Slower, exact.",
)
@click.option(
    "--size-only",
    is_flag=True,
    help="Treat files of equal size as identical, ignoring timestamps.",
)
@dry_run_option
@yes_option
@verbose_option
def sync(
    source: tuple[str, ...],
    destination: str,
    two_way: bool,
    missing: str,
    match: tuple[str, ...],
    exclude: tuple[str, ...],
    match_from: Optional[str],
    exclude_from: Optional[str],
    gitignore: bool,
    files_from: Optional[str],
    min_size: Optional[str],
    max_size: Optional[str],
    raw_patterns: bool,
    delete: bool,
    mirror: bool,
    backup_dir: Optional[str],
    stats: bool,
    ssh_port: Optional[int],
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    bwlimit: Optional[str],
    no_compress: bool,
    sudo: bool,
    ignore_existing: bool,
    existing: bool,
    checksum: bool,
    size_only: bool,
    dry_run: bool,
    assume_yes: bool,
    verbose: int,
) -> None:
    """Copy files or directories over SSH with rsync.

    \b
    Wraps `rsync -azP -e "ssh -p <port>"`. Arguments are passed to rsync
    directly (no shell), so paths with spaces or quotes are safe. Without
    --ignore-existing, --update is used: only newer source files transfer.
    Hosts from ~/.ssh/config work as `host:/path`; their Port/User are honored.

    \b
    With --two-way, the two directories are compared first: newer files replace
    older ones in either direction, files existing on only one side are asked
    about (or handled with --missing), and conflicting equal-timestamp files are
    left untouched. --dry-run prints the complete plan without changing anything.

    \b
    Examples:
      pyssh sync -s ./site -d me@vps:/srv/site -p 22
      pyssh sync -s ./site -d prod:/srv/site
      pyssh sync -s ./photos -d me@vps:/srv/pics --match '*.{jpg,png}'
      pyssh sync -s ./site -d me@vps:2222:/srv/site --two-way --dry-run
      pyssh sync -s ./site -d prod:/srv/site --two-way --missing copy
      pyssh sync -s ./repo -d me@vps:/srv/repo --gitignore -e '.git'
      pyssh sync -s ./site -d me@vps:/srv/site --mirror --dry-run
      pyssh sync -s me@vps:/srv/site -d ./backup --bwlimit 500k
      pyssh sync -s a.txt -s b.txt -s './photos/*.jpg' -d me@vps:/srv/
    """
    if two_way:
        incompatible = [
            flag
            for enabled, flag in (
                (delete, "--delete"),
                (mirror, "--mirror"),
                (existing, "--existing"),
                (ignore_existing, "--ignore-existing"),
                (files_from is not None, "--files-from"),
            )
            if enabled
        ]
        if incompatible:
            raise click.ClickException(
                f"{', '.join(incompatible)} cannot be used with --two-way; "
                "two-way handles missing files with --missing and its own delete confirmation."
            )
        if len(source) != 1:
            raise click.ClickException(
                "Two-way sync needs exactly one source and one destination directory."
            )
    elif missing != "ask":
        raise click.ClickException("--missing only applies to --two-way.")

    _require("rsync", "Install rsync (Termux: `pkg install rsync`).")

    parsed_sources = [parse_rsync_target(spec) for spec in source]
    parsed_destination = parse_rsync_target(destination)
    all_targets = (*parsed_sources, parsed_destination)

    password: Optional[str] = None
    password_target: Optional[ParsedRsyncTarget] = None
    for parsed in all_targets:
        if parsed.password:
            if password:
                raise click.ClickException(
                    "Only one side can carry a password; rsync opens a single SSH connection."
                )
            password = parsed.password
            password_target = parsed

    target_ports = {parsed.port for parsed in all_targets if parsed.port is not None}
    if len(target_ports) > 1:
        raise click.ClickException(
            f"Targets request different SSH ports ({', '.join(map(str, sorted(target_ports)))})."
        )
    target_port = next(iter(target_ports), None)
    if ssh_port is not None and target_port is not None and ssh_port != target_port:
        raise click.ClickException(
            f"--ssh-port {ssh_port} conflicts with the port {target_port} in the target."
        )
    effective_port = ssh_port if ssh_port is not None else target_port

    resolved_sources: list[str] = []
    for parsed in parsed_sources:
        if parsed.is_remote:
            resolved_sources.append(parsed.target)
        else:
            resolved_sources.extend(_expand_local_glob(parsed.target))
    destination = parsed_destination.target

    hosts_seen = {parsed.host for parsed in all_targets if parsed.host}
    if len(hosts_seen) > 1:
        raise click.ClickException(
            f"Sources and destination point at different hosts ({', '.join(sorted(hosts_seen))}); "
            "rsync opens a single SSH connection."
        )

    if password is None:
        for parsed in all_targets:
            if parsed.host and parsed.user is None:
                password = store.get_secret(parsed.host)
                if password:
                    password_target = parsed
                    break

    if password and password_target:
        known_host, known_port = _sync_known_endpoint(
            password_target, effective_port, ssh_options
        )
        knownhosts.require_known(password_target.target, known_host, known_port)

    if exclude_from:
        exclude = (*exclude, *rsync.read_pattern_file(Path(exclude_from)))
    if match_from:
        match = (*match, *rsync.read_pattern_file(Path(match_from)))

    plan = rsync.RsyncOptions(
        sources=tuple(resolved_sources),
        destination=destination,
        ssh_command=_rsync_ssh_command(effective_port, identity, ssh_options, password),
        ignore_existing=ignore_existing,
        existing=existing,
        checksum=checksum,
        size_only=size_only,
        compress=not no_compress,
        bwlimit=bwlimit,
        sudo=sudo,
        delete=delete,
        mirror=mirror,
        backup_dir=backup_dir,
        stats=stats,
        dry_run=dry_run,
        exclude=tuple(exclude),
        match=tuple(match),
        gitignore=gitignore,
        files_from=files_from,
        min_size=min_size,
        max_size=max_size,
        raw_patterns=raw_patterns,
        verbose=verbose,
    )
    if two_way:
        if len(resolved_sources) != 1:
            raise click.ClickException(
                "Two-way sync needs exactly one source and one destination directory."
            )
        source_root = _normalize_sync_root(resolved_sources[0])
        destination_root = _normalize_sync_root(destination)
        base = replace(
            plan,
            sources=(source_root,),
            destination=destination_root,
            delete=False,
            mirror=False,
            ignore_existing=False,
            existing=False,
            files_from=None,
        )
        plan_base = replace(
            base,
            dry_run=True,
            out_format=rsync.PLAN_OUT_FORMAT,
            backup_dir=None,
            stats=False,
            verbose=0,
        )
        # --stats is a summary flag; in two-way mode a plan run has no summary
        # and multiple action passes would repeat it, so drop it there.
        base = replace(base, stats=False)
        if stats and not dry_run:
            console.warn("--stats is not reported per pass in --two-way mode; ignoring it.")
        forward = replace(plan_base, sources=(source_root,), destination=destination_root)
        reverse = replace(plan_base, sources=(destination_root,), destination=source_root)
        push_output = _run_rsync(
            rsync.build_rsync_command(forward), password, verbose, capture=True
        )
        pull_output = _run_rsync(
            rsync.build_rsync_command(reverse), password, verbose, capture=True
        )
        changes = _build_two_way_plan(push_output, pull_output)
        actions = _resolve_two_way_plan(
            changes, missing, None if dry_run else _ask_missing_action
        )
        _print_two_way_plan(actions, dry_run)
        if dry_run:
            return
        delete_count = len(actions.delete_source) + len(actions.delete_destination)
        if delete_count and not console.confirm(
            f"Delete {console.plural(delete_count, 'selected file')}?",
            assume_yes,
            default=False,
        ):
            raise click.Abort()
        base = replace(base, dry_run=False)
        _run_two_way_transfer(
            source_root, destination_root, actions.push, base, password, verbose
        )
        _run_two_way_transfer(
            destination_root, source_root, actions.pull, base, password, verbose
        )
        _run_two_way_deletions(
            source_root, actions.delete_source, base, password, verbose
        )
        _run_two_way_deletions(
            destination_root, actions.delete_destination, base, password, verbose
        )
        return

    cmd = rsync.build_rsync_command(plan)

    if plan.deletes and not dry_run:
        what = "everything not matching" if match else "files missing from the source"
        if not console.confirm(
            f"Delete {what} under {destination}?", assume_yes, default=False
        ):
            raise click.Abort()

    _run_rsync(cmd, password, verbose)


@ssh_management.command()
@click.option("--json", "as_json", is_flag=True, help="Print state as JSON.")
def status(as_json: bool) -> None:
    """List tunnels started by pyssh that are still running.

    \b
    Examples:
      pyssh status
      pyssh status --json
    """
    states = load_states()
    if as_json:
        console.emit_json(states)
        return
    if not states:
        console.result("No pyssh tunnels are running.")
        return
    rows = []
    for state in states:
        forwards = " ".join(state.get("forwards", []))
        socks = (
            f"socks5://{state.get('bind', '127.0.0.1')}:{state['socks_port']}"
            if state.get("socks_port")
            else forwards
        )
        rows.append(
            {
                "name": Path(state["_file"]).stem,
                "kind": state.get("kind", ""),
                "socks": socks,
                "server": state.get("server", ""),
                "pids": ",".join(str(pid) for pid in state.get("pids", [])),
                "uptime": _uptime(state.get("started_at")),
            }
        )
    console.print_rows(rows, ["name", "kind", "socks", "server", "pids", "uptime"])


def _uptime(started_at: Optional[float]) -> str:
    if not started_at:
        return ""
    from pytoolbox.core.intervals import format_duration

    return format_duration(time.time() - float(started_at))


@ssh_management.command()
@click.argument("name", required=False)
@click.option("-a", "--all", "stop_all", is_flag=True, help="Stop every running tunnel.")
def stop(name: Optional[str], stop_all: bool) -> None:
    """Stop a background tunnel by NAME (see `pyssh status`), or all of them.

    \b
    Examples:
      pyssh stop tunnel-9998
      pyssh stop --all
    """
    states = load_states()
    if not states:
        console.result("No pyssh tunnels are running.")
        return
    if not name and not stop_all:
        raise click.ClickException("Provide a tunnel NAME or use --all. See `pyssh status`.")

    targets = states if stop_all else [s for s in states if Path(s["_file"]).stem == name]
    if not targets:
        raise click.ClickException(f"No running tunnel named {name!r}.")

    for state in targets:
        control = state.get("control")
        destination = state.get("destination")
        if not (control and destination and session.stop_master(Path(control), destination)):
            terminate(state.get("pids", []))
        Path(state["_file"]).unlink(missing_ok=True)
        console.result(f"Stopped {Path(state['_file']).stem}.")


# ═══════════════════════════════════════════════════════════════════
# Secrets and tags
# ═══════════════════════════════════════════════════════════════════


@ssh_management.group(cls=AliasedGroup)
def secret() -> None:
    """Passwords for hosts in your ~/.ssh/config.

    \b
    Key authentication is always preferable; this is for the servers that
    will not have it. Passwords go to the OS keyring when there is one,
    and never onto a command line.

    \b
    Examples:
      pyssh secret set prod-web
      pyssh secret list
      pyssh secret rm prod-web
    """


@secret.command("set")
@click.argument("name")
@click.option(
    "--insecure-plaintext",
    is_flag=True,
    help="Store the password in the 0600 config file when no keyring works.",
)
def secret_set(name: str, insecure_plaintext: bool) -> None:
    """Store the password for NAME, prompting for it.

    \b
    Examples:
      pyssh secret set prod-web
      pyssh secret set termux-box --insecure-plaintext
    """
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True, err=True)
    tier = store.set_secret(name, password, allow_plaintext=insecure_plaintext)
    if tier == store.TIER_PLAINTEXT:
        console.warn(f"{name}'s password is stored in plain text at {store.store_path()}.")
    console.success(f"Stored {name}'s password ({tier}).")


@secret.command("rm")
@click.argument("name")
def secret_rm(name: str) -> None:
    """Forget the password for NAME.

    \b
    Examples:
      pyssh secret rm prod-web
    """
    if not store.remove_secret(name):
        raise click.ClickException(f"No password is stored for {name!r}.")
    console.success(f"Forgot {name}'s password.")


@secret.command("list")
@json_option
def secret_list(as_json: bool) -> None:
    """List hosts with a stored password, and where it is kept.

    \b
    Examples:
      pyssh secret list
      pyssh secret list --json
    """
    rows = [
        {"name": item.name, "tier": item.tier}
        for item in store.entries()
        if item.tier != store.TIER_NONE
    ]
    if not rows and not as_json:
        console.result("No passwords are stored.")
        return
    console.print_rows(rows, ["name", "tier"], as_json=as_json)


@ssh_management.group(cls=AliasedGroup, name="hosts", invoke_without_command=True)
@click.option("-t", "--tag", "tag_filter", help="Only hosts carrying this tag.")
@json_option
@click.pass_context
def hosts_cmd(ctx: click.Context, tag_filter: Optional[str], as_json: bool) -> None:
    """List the hosts pyssh can reach, and manage their tags.

    \b
    Names come from ~/.ssh/config; tags and stored passwords come from
    pyssh. A name pyssh has a tag or password for is listed even when it
    is not in your ssh config.

    \b
    Examples:
      pyssh hosts
      pyssh hosts --tag prod --json
      pyssh hosts tag add prod web1 web2
    """
    if ctx.invoked_subcommand is not None:
        return

    stored = {item.name: item for item in store.entries()}
    names = list(hosts.config_host_names())
    names += [name for name in sorted(stored) if name not in names]

    rows = []
    for name in names:
        item = stored.get(name)
        tags = list(item.tags) if item else []
        if tag_filter and tag_filter not in tags:
            continue
        rows.append(
            {
                "name": name,
                "tags": ",".join(tags),
                "secret": item.tier if item else store.TIER_NONE,
            }
        )

    if not rows and not as_json:
        console.result("No hosts found. Add one to ~/.ssh/config.")
        return
    console.print_rows(rows, ["name", "tags", "secret"], as_json=as_json)


@hosts_cmd.group(cls=AliasedGroup, name="tag")
def hosts_tag() -> None:
    """Group hosts so `pyssh exec --tag` can address them together.

    \b
    Examples:
      pyssh hosts tag add prod web1 web2
      pyssh hosts tag rm prod web2
    """


@hosts_tag.command("add")
@click.argument("tag_name")
@click.argument("names", nargs=-1, required=True)
def hosts_tag_add(tag_name: str, names: tuple[str, ...]) -> None:
    """Tag each of NAMES with TAG_NAME.

    \b
    Examples:
      pyssh hosts tag add prod web1 web2
      pyssh hosts tag add db mpars-bi
    """
    for name in names:
        store.add_tags(name, [tag_name])
    console.success(f"Tagged {console.plural(len(names), 'host')} with {tag_name!r}.")


@hosts_tag.command("rm")
@click.argument("tag_name")
@click.argument("names", nargs=-1, required=True)
def hosts_tag_rm(tag_name: str, names: tuple[str, ...]) -> None:
    """Remove TAG_NAME from each of NAMES.

    \b
    Examples:
      pyssh hosts tag rm prod web2
    """
    for name in names:
        store.remove_tags(name, [tag_name])
    console.success(f"Removed {tag_name!r} from {console.plural(len(names), 'host')}.")


# ═══════════════════════════════════════════════════════════════════
# Connect
# ═══════════════════════════════════════════════════════════════════


@ssh_management.command()
@click.argument("name")
@click.option("-L", "--local", "local_forwards", multiple=True, metavar="SPEC",
              help="Forward a local port to the remote side: port:host:hostport, "
                   "or bind:port:host:hostport. Repeatable.")
@click.option("-R", "--remote", "remote_forwards", multiple=True, metavar="SPEC",
              help="Forward a remote port back here: port:host:hostport, or "
                   "bind:port:host:hostport. A bare port, or bind:port, asks for a "
                   "SOCKS proxy the server can use instead. Repeatable.")
@click.option("-D", "--dynamic", "dynamic_forwards", multiple=True, metavar="SPEC",
              help="Open a local SOCKS5 proxy on PORT, or bind:PORT to choose the "
                   "interface. Repeatable.")
@click.option("-N", "--no-command", is_flag=True, help="Forward only; do not start a shell.")
@click.option("-t", "--tty", is_flag=True, help="Force a TTY (for interactive remote programs).")
@click.option("-b", "--background", is_flag=True,
              help="Return once the forwards are up, leaving them running.")
@click.option("--public", is_flag=True,
              help="Bind local forwards to 0.0.0.0 so the LAN can reach them.")
@click.option("-i", "--identity", type=click.Path(dir_okay=False), help="Private key file.")
@click.option("-o", "--ssh-option", "ssh_options", multiple=True,
              help="Extra `ssh -o` option, repeatable.")
@verbose_option
def connect(
    name: str,
    local_forwards: tuple[str, ...],
    remote_forwards: tuple[str, ...],
    dynamic_forwards: tuple[str, ...],
    no_command: bool,
    tty: bool,
    background: bool,
    public: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    verbose: int,
) -> None:
    """Open a connection to NAME, with any forwards you need.

    \b
    NAME is a host in your ~/.ssh/config, or a 'user@host:port' spec. With no
    forwards this is an interactive shell; -L, -R and -D can be combined and
    repeated in one connection.

    \b
    Examples:
      pyssh connect prod
      pyssh connect prod -L 5432:db.internal:5432 -b
      pyssh connect prod -R 8080:localhost:3000 -D 1080 -b
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    target = apply_stored_secret(hosts.resolve_target(name))
    _guard_host_key(target)

    forwards = command.forward_args(
        local=local_forwards, remote=remote_forwards, dynamic=dynamic_forwards, public=public
    )
    listeners = command.local_listeners(
        local=local_forwards, dynamic=dynamic_forwards, public=public
    )

    if public and remote_forwards:
        console.warn(
            "A remote forward binds the server's loopback unless its sshd sets "
            "'GatewayPorts yes' or 'clientspecified'. Check there if other machines "
            "cannot reach it."
        )

    for host, port in listeners:
        if not port_is_free(port, host):
            raise click.ClickException(
                f"Local port {port} is already in use. Pick another, or run "
                "`pyssh status` to see sessions started by pyssh."
            )

    if background:
        session_name = f"connect-{listeners[0][1] if listeners else os.getpid()}"
        state = _open_background_session(
            target, forwards, listeners, session_name, "connect",
            identity, ssh_options, verbose,
        )
        console.success(f"Connected to {target.spec} in the background.", verbose)
        if state is not None:
            console.echo(f"Stop it with: pyssh stop {session_name}", err=True)
        return

    password_file = _password_file(target.password, "c")
    try:
        cmd = build_ssh_command(
            target,
            [*forwards, *(["-t"] if tty else [])],
            identity=identity,
            password_file=password_file,
            extra_opts=ssh_options,
            no_command=no_command or bool(forwards and not tty),
            strict_host_keys=bool(target.password),
        )
        console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
        raise SystemExit(subprocess.call(cmd))
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)


def _preset_session(
    name: str,
    local: Sequence[str],
    remote: Sequence[str],
    dynamic: Sequence[str],
    public: bool,
    background: bool,
    identity: Optional[str],
    ssh_options: Sequence[str],
    verbose: int,
) -> None:
    """Shared body for the forward/reverse presets."""
    ctx = click.get_current_context()
    ctx.invoke(
        connect,
        name=name,
        local_forwards=local,
        remote_forwards=remote,
        dynamic_forwards=dynamic,
        no_command=True,
        tty=False,
        background=background,
        public=public,
        identity=identity,
        ssh_options=ssh_options,
        verbose=verbose,
    )


@ssh_management.command()
@click.argument("name")
@click.option("-L", "--local", "local_forwards", multiple=True, required=True, metavar="SPEC",
              help="port:host:hostport, or bind:port:host:hostport. Repeatable.")
@click.option("-b", "--background", is_flag=True, help="Return once the forward is up.")
@click.option("--public", is_flag=True, help="Bind 0.0.0.0 so the LAN can reach it.")
@click.option("-i", "--identity", type=click.Path(dir_okay=False), help="Private key file.")
@click.option("-o", "--ssh-option", "ssh_options", multiple=True, help="Extra `ssh -o` option.")
@verbose_option
def forward(
    name: str,
    local_forwards: tuple[str, ...],
    background: bool,
    public: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    verbose: int,
) -> None:
    """Bring a remote service to a local port.

    \b
    Examples:
      pyssh forward prod -L 5432:db.internal:5432
      pyssh forward prod -L 6379:cache:6379 -b
    """
    _preset_session(
        name, local_forwards, (), (), public, background, identity, ssh_options, verbose
    )


@ssh_management.command()
@click.argument("name")
@click.option("-R", "--remote", "remote_forwards", multiple=True, required=True, metavar="SPEC",
              help="port:host:hostport, or bind:port:host:hostport. A bare port, or "
                   "bind:port, asks for a SOCKS proxy the server can use instead. Repeatable.")
@click.option("-b", "--background", is_flag=True, help="Return once the forward is up.")
@click.option("--public", is_flag=True,
              help="Ask the server to bind 0.0.0.0. Needs GatewayPorts there.")
@click.option("-i", "--identity", type=click.Path(dir_okay=False), help="Private key file.")
@click.option("-o", "--ssh-option", "ssh_options", multiple=True, help="Extra `ssh -o` option.")
@verbose_option
def reverse(
    name: str,
    remote_forwards: tuple[str, ...],
    background: bool,
    public: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    verbose: int,
) -> None:
    """Expose a local service on the remote server.

    \b
    A bare port -- `-R 1080` -- gives the server a SOCKS proxy through your
    machine instead, which is how a locked-down box gets internet access.

    \b
    Examples:
      pyssh reverse prod -R 8080:localhost:3000
      pyssh reverse prod -R 1080 -b
    """
    _preset_session(
        name, (), remote_forwards, (), public, background, identity, ssh_options, verbose
    )


# ═══════════════════════════════════════════════════════════════════
# Exec
# ═══════════════════════════════════════════════════════════════════


@ssh_management.command(
    "exec", context_settings={**CONTEXT_SETTINGS, "ignore_unknown_options": True}
)
@click.argument("args", nargs=-1, required=True)
@click.option("--tag", help="Run on every host carrying this tag instead of one NAME.")
# exec deliberately has no short options (see --verbose below for why): a
# remote command containing -P, -t, -i, -o or -v is common (grep -o, sort -o,
# rm -i, tar -t, curl -v), and pyssh's own options are matched anywhere on the
# line, including after NAME, so a short form here would silently eat part of
# the remote command instead of erroring. Long forms only; `--` still escapes
# a remote command that collides with one of pyssh's own long options.
@click.option("--parallel", default=1, show_default=True, type=click.IntRange(1, 64),
              help="How many hosts to run on at once.")
@click.option("--cd", "workdir", metavar="DIR", help="Run the command in DIR.")
@click.option("--env", "env_pairs", multiple=True, metavar="NAME=VALUE",
              help="Export a variable before running. Repeatable.")
@click.option("--sudo", is_flag=True, help="Run as root with `sudo -n`. Needs passwordless sudo.")
@click.option(
    "--tty", is_flag=True,
    help="Force a TTY, for interactive remote programs. Inert with --tag or --json: "
    "ssh sends a single -t, which it silently drops whenever output is captured "
    "rather than connected to a real terminal (confirmed -- see docs/pyssh.md).",
)
@click.option("--identity", type=click.Path(dir_okay=False), help="Private key file.")
@click.option("--ssh-option", "ssh_options", multiple=True, help="Extra `ssh -o` option.")
@json_option
# Not the shared verbose_option: it hardcodes -v, which would collide with a
# remote command like `curl -v` for the same reason noted above. Do not
# "tidy" this back to @verbose_option.
@click.option("--verbose", count=True,
              help="Increase output detail. Repeat for more (--verbose --verbose).")
def exec_command(
    args: tuple[str, ...],
    tag: Optional[str],
    parallel: int,
    workdir: Optional[str],
    env_pairs: tuple[str, ...],
    sudo: bool,
    tty: bool,
    identity: Optional[str],
    ssh_options: tuple[str, ...],
    as_json: bool,
    verbose: int,
) -> None:
    """Run a command on one host, or on every host with a tag.

    \b
    Usage is `pyssh exec NAME COMMAND...` or `pyssh exec --tag TAG COMMAND...`.
    Arguments are joined with spaces and interpreted by the remote shell,
    exactly as `ssh host cmd` does, so quote anything with pipes or globs you
    want the far side to expand. One host's output passes straight through, so
    it can be piped and redirected; a group's is prefixed with the host name.

    \b
    Examples:
      pyssh exec prod 'uptime'
      pyssh exec prod --cd /srv/app --env CI=1 'git pull && make'
      pyssh exec --tag prod --parallel 8 'systemctl is-active nginx'
      pyssh exec prod -- curl --verbose https://example.com
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")

    if tag:
        names = store.names_with_tag(tag)
        if not names:
            raise click.ClickException(
                f"No hosts are tagged {tag!r}. Tag some with `pyssh hosts tag add {tag} NAME`."
            )
        remote_command = " ".join(args)
    else:
        if len(args) < 2:
            raise click.ClickException(
                "Provide a host and a command, or use --tag. Example: pyssh exec prod 'uptime'."
            )
        names = [args[0]]
        remote_command = " ".join(args[1:])

    wrapped = remote.wrap_command(remote_command, workdir=workdir, env=env_pairs, sudo=sudo)
    grouped = bool(tag)

    jobs: list[tuple[str, list[str]]] = []
    secret_files: list[Path] = []
    try:
        for name in names:
            target = apply_stored_secret(hosts.resolve_target(name))
            _guard_host_key(target)
            password_file = _password_file(target.password, f"x{len(secret_files)}")
            if password_file is not None:
                secret_files.append(password_file)
            # A captured worker cannot answer a prompt, so a group refuses to be
            # asked. A stored password goes through sshpass and never prompts.
            options = list(ssh_options)
            if grouped and not target.password:
                options.append("BatchMode=yes")
            cmd = build_ssh_command(
                target,
                ["-t"] if tty else [],
                identity=identity,
                password_file=password_file,
                extra_opts=options,
                no_command=False,
                strict_host_keys=bool(target.password),
            )
            cmd.append(wrapped)
            console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
            jobs.append((name, cmd))

        if not grouped:
            result = remote.run(jobs[0][1], jobs[0][0], capture=as_json)
            if as_json:
                console.emit_json([_exec_row(result)])
            raise SystemExit(result.returncode)

        results = remote.run_many(jobs, parallel=parallel)
    finally:
        for path in secret_files:
            with suppress(OSError):
                path.unlink(missing_ok=True)

    if as_json:
        console.emit_json([_exec_row(item) for item in results])
    else:
        for item in results:
            for line in item.stdout.splitlines():
                console.result(f"{item.name} | {line}")
            for line in item.stderr.splitlines():
                console.echo(f"{item.name} | {line}", err=True)
            if not item.ok:
                console.error(f"{item.name} exited with code {item.returncode}.")

    failed = [item.name for item in results if not item.ok]
    if failed:
        raise SystemExit(1)
    console.success(f"Ran on {console.plural(len(results), 'host')}.", verbose)


def _exec_row(result: remote.ExecResult) -> dict:
    return {
        "name": result.name,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


# ═══════════════════════════════════════════════════════════════════
# Clipboard
# ═══════════════════════════════════════════════════════════════════


#: Directory holding the relayed clipboard file on the remote host.
CLIPBOARD_REMOTE_DIR = "~/.cache/pytoolbox"
#: Where a pushed clipboard is stored on the remote host.
CLIPBOARD_REMOTE_PATH = f"{CLIPBOARD_REMOTE_DIR}/clipboard"


def _clipboard_ssh_command(
    target: hosts.Target,
    remote_command: str,
    identity: Optional[str],
    ssh_options: Sequence[str],
    password_file: Optional[Path],
) -> list[str]:
    cmd = build_ssh_command(
        target,
        [],
        identity=identity,
        password_file=password_file,
        extra_opts=ssh_options,
        no_command=False,
        strict_host_keys=bool(target.password),
    )
    cmd.append(remote_command)
    return cmd


def _clipboard_options(func):
    func = verbose_option(func)
    func = click.option(
        "-o", "--ssh-option", "ssh_options", multiple=True,
        help="Extra `ssh -o` option, repeatable.",
    )(func)
    func = click.option(
        "-i", "--identity", type=click.Path(dir_okay=False),
        help="Private key file to authenticate with.",
    )(func)
    return func


@ssh_management.group(cls=AliasedGroup, name="clipboard")
def clipboard_group() -> None:
    """Relay clipboard text through a remote host.

    \b
    Not a real remote GUI clipboard: push and pull a plain text file kept at
    ~/.cache/pytoolbox/clipboard on the remote side, so it works on any host
    you can SSH into, headless or not -- and doubles as a way to move text
    between two machines that share a host but not a clipboard.

    \b
    Examples:
      pyssh clipboard push prod
      pyssh clipboard pull prod
    """


@clipboard_group.command("push")
@click.argument("name")
@_clipboard_options
def clipboard_push(
    name: str, identity: Optional[str], ssh_options: tuple[str, ...], verbose: int
) -> None:
    """Send the local clipboard to NAME.

    \b
    Examples:
      pyssh clipboard push prod
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    text = clipboard.get_text()
    target = apply_stored_secret(hosts.resolve_target(name))
    _guard_host_key(target)

    password_file = _password_file(target.password, "clip")
    try:
        cmd = _clipboard_ssh_command(
            target,
            f"mkdir -p {CLIPBOARD_REMOTE_DIR} && cat > {CLIPBOARD_REMOTE_PATH}",
            identity,
            ssh_options,
            password_file,
        )
        console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
        completed = subprocess.run(cmd, input=text, capture_output=True, text=True)
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)

    if completed.returncode != 0:
        raise click.ClickException(
            completed.stderr.strip() or f"ssh exited with code {completed.returncode}."
        )
    console.success(
        f"Sent {console.plural(len(text), 'character')} of clipboard to {name}.", verbose
    )


@clipboard_group.command("pull")
@click.argument("name")
@_clipboard_options
def clipboard_pull(
    name: str, identity: Optional[str], ssh_options: tuple[str, ...], verbose: int
) -> None:
    """Write NAME's clipboard buffer to the local clipboard.

    \b
    Examples:
      pyssh clipboard pull prod
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    target = apply_stored_secret(hosts.resolve_target(name))
    _guard_host_key(target)

    password_file = _password_file(target.password, "clip")
    try:
        cmd = _clipboard_ssh_command(
            target, f"cat {CLIPBOARD_REMOTE_PATH}", identity, ssh_options, password_file
        )
        console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
        completed = subprocess.run(cmd, capture_output=True, text=True)
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)

    if completed.returncode != 0:
        hint = (
            f"No clipboard is stored on {name}. Push something there first with "
            f"`pyssh clipboard push {name}`."
        )
        detail = completed.stderr.strip()
        raise click.ClickException(f"{detail}\n{hint}" if detail else hint)

    clipboard.set_text(completed.stdout)
    console.success(
        f"Pulled {console.plural(len(completed.stdout), 'character')} from {name}'s clipboard.",
        verbose,
    )


# ═══════════════════════════════════════════════════════════════════
# Onboarding: keygen, copy-id and check
# ═══════════════════════════════════════════════════════════════════


@ssh_management.command()
@click.argument("name", required=False)
@click.option("-t", "--type", "key_type", default="ed25519", show_default=True,
              type=click.Choice(["ed25519", "rsa", "ecdsa"]), help="Key algorithm.")
@click.option("-f", "--file", "key_path", type=click.Path(dir_okay=False),
              help="Where to write the key. Defaults to ~/.ssh/id_<type>_<name> when "
                   "NAME is given, else ~/.ssh/id_<type>.")
@click.option("-C", "--comment", help="Comment to embed in the key.")
def keygen(name: Optional[str], key_type: str, key_path: Optional[str], comment: Optional[str]) -> None:
    """Generate an SSH key, optionally named for a host.

    \b
    ed25519 is the default: short, fast and the modern recommendation. With a
    NAME, the ~/.ssh/config lines that put the key to work are printed too.

    \b
    Examples:
      pyssh keygen prod
      pyssh keygen -t rsa -f ~/.ssh/id_rsa_legacy
    """
    _require("ssh-keygen", "Install OpenSSH (Termux: `pkg install openssh`).")
    suffix = f"_{name}" if name else ""
    path = Path(key_path).expanduser() if key_path else Path.home() / ".ssh" / f"id_{key_type}{suffix}"
    if path.exists():
        raise click.ClickException(
            f"{path} already exists. Pick another path with -f, or use it as it is."
        )
    try:
        paths.ensure_dir(path.parent, private=True)
    except OSError as exc:
        raise click.ClickException(f"Could not create {path.parent}: {exc}") from exc

    cmd = ["ssh-keygen", "-t", key_type, "-f", str(path)]
    if comment:
        cmd += ["-C", comment]
    completed = subprocess.run(cmd)
    if completed.returncode != 0:
        raise click.ClickException(f"ssh-keygen exited with code {completed.returncode}.")

    console.success(f"Wrote {path}.")
    if name:
        console.result(f"Host {name}\n    IdentityFile {path}")
        console.echo(f"Add those lines to ~/.ssh/config, then: pyssh copy-id {name}", err=True)


@ssh_management.command("copy-id")
@click.option("-i", "--identity", "public_key", type=click.Path(dir_okay=False),
              help="Public key to install. Defaults to ~/.ssh/id_ed25519_<name>.pub if it "
                   "exists, else ~/.ssh/id_ed25519.pub.")
@click.argument("name")
@verbose_option
def copy_id(name: str, public_key: Optional[str], verbose: int) -> None:
    """Install your public key on NAME so you can stop using a password.

    \b
    Examples:
      pyssh copy-id prod
      pyssh copy-id prod -i ~/.ssh/id_ed25519_prod.pub
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    if public_key:
        key = Path(public_key).expanduser()
        if not key.is_file():
            raise click.ClickException(
                f"{key} does not exist. Make one with `pyssh keygen {name}`, or point -i at yours."
            )
    else:
        # `keygen NAME` writes a name-specific key; prefer it over the generic
        # default so the documented keygen-then-copy-id flow works untouched.
        named_key = Path.home() / ".ssh" / f"id_ed25519_{name}.pub"
        generic_key = Path.home() / ".ssh" / "id_ed25519.pub"
        if named_key.is_file():
            key = named_key
        elif generic_key.is_file():
            key = generic_key
        else:
            raise click.ClickException(
                f"Neither {named_key} nor {generic_key} exists. "
                f"Make one with `pyssh keygen {name}`, or point -i at yours."
            )

    target = apply_stored_secret(hosts.resolve_target(name))
    _guard_host_key(target)
    password_file = _password_file(target.password, "k")
    try:
        if shutil.which("ssh-copy-id") is not None:
            cmd = ["ssh-copy-id", "-i", str(key)]
            if target.port is not None:
                cmd += ["-p", str(target.port)]
            cmd.append(target.spec)
        else:
            # Not every OpenSSH build ships ssh-copy-id; Termux is one.
            installer = (
                "umask 077; mkdir -p ~/.ssh; "
                f"printf '%s\\n' {shlex.quote(key.read_text(encoding='utf-8').strip())} "
                ">> ~/.ssh/authorized_keys"
            )
            cmd = build_ssh_command(target, [], no_command=False)
            cmd.append(installer)
        if password_file is not None:
            cmd = ["sshpass", "-f", str(password_file)] + cmd
        console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
        completed = subprocess.run(cmd)
    finally:
        if password_file is not None:
            password_file.unlink(missing_ok=True)

    if completed.returncode != 0:
        raise click.ClickException(f"Could not install the key on {name} (exit {completed.returncode}).")
    console.success(f"Installed {key.name} on {name}. Try: pyssh check {name}")
    console.echo(f"Once that works, drop the password: pyssh secret rm {name}", err=True)


@ssh_management.command()
@click.argument("name")
@click.option("--timeout", default=5, show_default=True, type=click.IntRange(1, 120),
              help="Seconds to wait for the connection.")
@json_option
@verbose_option
def check(name: str, timeout: int, as_json: bool, verbose: int) -> None:
    """Check that NAME is reachable and that authentication works.

    \b
    Runs a no-op remotely with BatchMode on, so a host that would prompt is
    reported as unreachable instead of hanging.

    \b
    Examples:
      pyssh check prod
      pyssh check prod --json
    """
    _require("ssh", "Install OpenSSH (Termux: `pkg install openssh`).")
    target = hosts.resolve_target(name)
    resolved = hosts.resolve_config(target.spec) if target.is_config_name else None

    cmd = build_ssh_command(
        target,
        [],
        extra_opts=[f"ConnectTimeout={timeout}", "BatchMode=yes"],
        no_command=False,
        keepalive=False,
    )
    cmd.append("true")

    console.info(f"$ {' '.join(cmd)}", verbose, threshold=1)
    started = time.monotonic()
    completed = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.monotonic() - started

    payload = {
        "name": name,
        "hostname": resolved.hostname if resolved else target.spec,
        "port": resolved.port if resolved else (target.port or 22),
        "reachable": completed.returncode == 0,
        "seconds": round(elapsed, 3),
        "error": completed.stderr.strip() or None,
    }
    if as_json:
        console.emit_json(payload)
    elif payload["reachable"]:
        console.result(f"{name} is reachable ({payload['hostname']}:{payload['port']}, {elapsed:.2f}s).")
    else:
        console.error(f"{name} is not reachable: {payload['error']}")

    if not payload["reachable"]:
        hint = knownhosts.failure_hint(
            completed.stderr, name, str(payload["hostname"]), port=int(payload["port"])
        )
        if hint:
            console.echo(hint, err=True)
        raise SystemExit(1)


if __name__ == "__main__":  # pragma: no cover
    ssh_management()
