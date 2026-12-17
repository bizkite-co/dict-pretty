"""Provision and inspect a local offline `dictd` server and dictionaries.

Reproduces the local-first setup (`dict`, `dictd`, `gcide`, `wn`, `foldoc`,
`jargon`, plus optional extras) on Debian/Ubuntu/WSL, handling both systemd
and SysV `service dictd start` environments.

Visual output follows verkit conventions: borderless tables with an `on grey23`
(ANSI 256 index 237) header band and two-space column padding.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from dict_pretty.highlight import (
    DIM,
    HEADER_BOLD,
    POS,
    RESET,
    SENSE,
    TAG,
    WARN,
    strip_ansi,
)

DICTD_DIR = Path("/usr/share/dictd")
DICTD_DB_LIST = Path("/var/lib/dictd/db.list")
SYSTEM_DICT_CONF = Path("/etc/dictd/dict.conf")

# Core bundle matching the reference local server setup
CORE_APT_PACKAGES: tuple[tuple[str, str, str], ...] = (
    ("dict", "", "DICT protocol CLI client (/usr/bin/dict)"),
    ("dictd", "", "Local DICT server listening on 127.0.0.1:2628"),
    ("dict-gcide", "gcide", "Collaborative International Dictionary of English"),
    ("dict-wn", "wn", "WordNet 3.0 lexical database (synonyms & senses)"),
    ("dict-foldoc", "foldoc", "Free On-line Dictionary of Computing"),
    ("dict-jargon", "jargon", "The Jargon File (hacker slang & computing folklore)"),
)

EXTRA_APT_PACKAGES: tuple[tuple[str, str, str], ...] = (
    ("dict-moby-thesaurus", "moby-thesaurus", "Moby Thesaurus II (30k roots, 2.5M synonyms)"),
    ("dict-vera", "vera", "V.E.R.A. — Virtual Entity of Relevant Acronyms"),
    ("dict-devil", "devil", "Ambrose Bierce's The Devil's Dictionary"),
    ("dict-elements", "elements", "Physical & chemical properties of elements"),
)

KNOWN_DB_DESCRIPTIONS: dict[str, str] = {
    db: desc
    for _, db, desc in (*CORE_APT_PACKAGES, *EXTRA_APT_PACKAGES)
    if db
}


@dataclass(frozen=True)
class LocalDbInfo:
    name: str
    entries: int
    description: str


@dataclass(frozen=True)
class ServerProbe:
    reachable: bool
    latency_ms: float | None
    banner: str


def _use_color() -> bool:
    return (
        sys.stdout.isatty()
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM") != "dumb"
    )


def _c(code: str, text: str, enabled: bool) -> str:
    return f"{code}{text}{RESET}" if enabled else text


def render_borderless_table(
    headers: list[str], rows: list[list[str]], color: bool
) -> str:
    """Render a borderless table matching `verkit.theme.DEFAULT` (`on grey23`, pad 2)."""
    widths = [len(strip_ansi(h)) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(strip_ansi(cell)))

    def pad_cell(cell: str, width: int, is_last: bool) -> str:
        vis = len(strip_ansi(cell))
        if is_last:
            return cell
        return cell + (" " * (width - vis + 2))

    hdr_cells = [
        pad_cell(h, widths[i], i == len(headers) - 1) for i, h in enumerate(headers)
    ]
    hdr_line = "".join(hdr_cells)
    # Pad header band across full table width so `on grey23` forms an unbroken bar
    total_width = sum(widths) + 2 * (len(headers) - 1)
    hdr_vis = len(strip_ansi(hdr_line))
    if hdr_vis < total_width:
        hdr_line += " " * (total_width - hdr_vis)

    lines = [_c(HEADER_BOLD, hdr_line, color)]
    for row in rows:
        lines.append(
            "".join(
                pad_cell(cell, widths[i], i == len(headers) - 1)
                for i, cell in enumerate(row)
            )
        )
    return "\n".join(lines)


def probe_dictd(host: str = "127.0.0.1", port: int = 2628, timeout: float = 0.6) -> ServerProbe:
    """Probe a DICT server over TCP and read its greeting banner."""
    t0 = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            data = sock.recv(512).decode("utf-8", errors="replace").strip()
            try:
                sock.sendall(b"QUIT\r\n")
            except OSError:
                pass
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        ok = data.startswith("220")
        return ServerProbe(reachable=ok, latency_ms=elapsed_ms, banner=data)
    except OSError as exc:
        return ServerProbe(reachable=False, latency_ms=None, banner=str(exc))


def scan_local_databases(dictd_dir: Path = DICTD_DIR) -> list[LocalDbInfo]:
    """Scan `/usr/share/dictd/*.index` for installed offline dictionaries."""
    if not dictd_dir.is_dir():
        return []

    # Respect configured order in `/var/lib/dictd/db.list` when present
    order_map: dict[str, int] = {}
    if DICTD_DB_LIST.is_file():
        try:
            text = DICTD_DB_LIST.read_text(encoding="utf-8", errors="replace")
            for idx, m in enumerate(
                re.finditer(r"^\s*database\s+(\S+)", text, re.MULTILINE)
            ):
                order_map[m.group(1)] = idx
        except OSError:
            pass

    found: list[LocalDbInfo] = []
    for index_path in sorted(dictd_dir.glob("*.index")):
        name = index_path.stem
        dz = dictd_dir / f"{name}.dict.dz"
        raw_dict = dictd_dir / f"{name}.dict"
        if not dz.is_file() and not raw_dict.is_file():
            continue
        entries = 0
        try:
            with index_path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    entries += chunk.count(b"\n")
        except OSError:
            entries = 0
        desc = KNOWN_DB_DESCRIPTIONS.get(name, f"Local dictionary ({index_path.name})")
        found.append(LocalDbInfo(name=name, entries=entries, description=desc))

    found.sort(key=lambda d: (order_map.get(d.name, 999), d.name))
    return found


def read_configured_servers(home: Path | None = None) -> tuple[Path | None, list[str]]:
    """Return `(active_config_file, servers)` following `dict` resolution rules."""
    user_home = home or Path.home()
    candidates = [user_home / ".dictrc", SYSTEM_DICT_CONF]
    for cfg in candidates:
        if cfg.is_file():
            servers: list[str] = []
            try:
                for raw_line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = raw_line.split("#", 1)[0].strip()
                    m = re.match(r"^server\s+(\S+)", line)
                    if m:
                        servers.append(m.group(1))
            except OSError:
                pass
            return cfg, servers
    return None, []


def dpkg_installed(pkg: str) -> bool:
    """Return True if Debian/Ubuntu package `pkg` is currently installed."""
    res = subprocess.run(
        ["dpkg-query", "-W", "-f=${Status}", pkg],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        check=False,
    )
    return res.returncode == 0 and "install ok installed" in res.stdout


def print_status(color: bool | None = None) -> int:
    """Print a borderless health & inventory summary for the local DICT stack."""
    c = _use_color() if color is None else color

    dict_bin = "/usr/bin/dict" if Path("/usr/bin/dict").is_file() else shutil.which("dict")
    dictd_bin = (
        "/usr/sbin/dictd" if Path("/usr/sbin/dictd").is_file() else shutil.which("dictd")
    )
    probe = probe_dictd()
    cfg_path, servers = read_configured_servers()
    dbs = scan_local_databases()

    client_status = (
        _c(POS, dict_bin, c) if dict_bin else _c(WARN, "missing (install 'dict')", c)
    )
    if probe.reachable and probe.latency_ms is not None:
        daemon_status = (
            f"{_c(POS, 'running', c)} on 127.0.0.1:2628 "
            f"{_c(DIM, f'({probe.latency_ms:.1f} ms)', c)}"
        )
    elif dictd_bin:
        daemon_status = f"{_c(WARN, 'stopped / unreachable', c)} ({dictd_bin} installed)"
    else:
        daemon_status = _c(WARN, "not installed (install 'dictd')", c)

    if cfg_path:
        srv_str = ", ".join(servers) if servers else "(no servers listed)"
        first_local = bool(servers and servers[0] in ("localhost", "127.0.0.1"))
        badge = _c(POS, srv_str, c) if first_local else _c(TAG, srv_str, c)
        cfg_status = f"{badge} {_c(DIM, f'({cfg_path})', c)}"
    else:
        cfg_status = _c(WARN, "no ~/.dictrc or /etc/dictd/dict.conf found", c)

    comp_rows = [
        ["Client", client_status],
        ["Local server", daemon_status],
        ["Server order", cfg_status],
    ]
    sys.stdout.write(render_borderless_table(["Component", "Status"], comp_rows, c) + "\n\n")

    if dbs:
        db_rows = [
            [
                _c(SENSE, db.name, c),
                f"{db.entries:,}",
                db.description,
            ]
            for db in dbs
        ]
        sys.stdout.write(
            render_borderless_table(["Database", "Entries", "Description"], db_rows, c)
            + "\n"
        )
    else:
        sys.stdout.write(
            _c(WARN, "No local dictionaries found in /usr/share/dictd.", c)
            + " Run 'dict-pretty-setup' to install gcide, wn, foldoc, and jargon.\n"
        )

    return 0 if (dict_bin and probe.reachable and dbs) else 1


def _sudo_prefix() -> list[str]:
    if os.geteuid() == 0:
        return []
    if shutil.which("sudo"):
        return ["sudo"]
    return []


def _run_step(cmd: list[str], dry_run: bool, color: bool) -> int:
    printable = " ".join(shlex.quote(part) for part in cmd)
    prefix = _c(TAG, "[dry-run]", color) if dry_run else _c(SENSE, "==>", color)
    sys.stdout.write(f"{prefix} {printable}\n")
    sys.stdout.flush()
    if dry_run:
        return 0
    return subprocess.run(cmd, check=False).returncode


def configure_dictrc(mode: str, dry_run: bool, color: bool, home: Path | None = None) -> None:
    """Write or update `~/.dictrc` for `--local-only` or `--allow-remote`."""
    user_home = home or Path.home()
    dictrc = user_home / ".dictrc"
    if mode == "local-only":
        desired = (
            "# Managed by dict-pretty-setup (--local-only)\n"
            "# Query only the local dictd server; never stall on remote fallback.\n"
            "server localhost\n"
        )
    else:
        desired = (
            "# Managed by dict-pretty-setup (--allow-remote)\n"
            "# Prefer local dictd server; fall back to dict.org if localhost is down.\n"
            "server localhost\n"
            "server dict.org\n"
        )

    if dictrc.is_file():
        existing = dictrc.read_text(encoding="utf-8", errors="replace")
        if existing == desired:
            sys.stdout.write(f"{_c(DIM, '~/.dictrc already up to date.', color)}\n")
            return
        bak = user_home / ".dictrc.dict-pretty.bak"
        if not bak.exists() and "Managed by dict-pretty-setup" not in existing:
            if dry_run:
                sys.stdout.write(f"{_c(TAG, '[dry-run]', color)} backup {dictrc} -> {bak}\n")
            else:
                shutil.copy2(dictrc, bak)

    if dry_run:
        sys.stdout.write(f"{_c(TAG, '[dry-run]', color)} write {dictrc} ({mode})\n")
        return

    dictrc.write_text(desired, encoding="utf-8")
    sys.stdout.write(f"{_c(POS, 'Updated', color)} {dictrc} ({mode})\n")


def setup_local_server(
    *,
    extra: bool = False,
    local_only: bool = False,
    allow_remote: bool = False,
    yes: bool = False,
    dry_run: bool = False,
) -> int:
    """Install and start `dictd` + core offline dictionaries on Debian/Ubuntu/WSL."""
    c = _use_color()
    sudo = _sudo_prefix()

    if not shutil.which("apt-get") or not shutil.which("dpkg-query"):
        sys.stderr.write(
            _c(WARN, "Automatic package installation currently targets Debian/Ubuntu/WSL (apt).", c)
            + "\nInstall 'dictd' and dictionary databases with your distro's package manager,\n"
            "then run 'dict-pretty-setup --status' to verify localhost:2628.\n"
        )
        return 2

    bundle = list(CORE_APT_PACKAGES) + (list(EXTRA_APT_PACKAGES) if extra else [])
    wanted_pkgs = [pkg for pkg, _, _ in bundle]
    missing_pkgs = [pkg for pkg in wanted_pkgs if not dpkg_installed(pkg)]

    if missing_pkgs:
        apt_flags = ["-y"] if yes else []
        rc = _run_step([*sudo, "apt-get", "update"], dry_run=dry_run, color=c)
        if rc != 0:
            return rc
        rc = _run_step(
            [*sudo, "apt-get", "install", *apt_flags, *missing_pkgs],
            dry_run=dry_run,
            color=c,
        )
        if rc != 0:
            return rc
    else:
        sys.stdout.write(
            f"{_c(POS, 'Packages already installed:', c)} {', '.join(wanted_pkgs)}\n"
        )

    # Refresh /var/lib/dictd/db.list if dictdconfig is present and packages changed or list missing
    if shutil.which("dictdconfig") and (missing_pkgs or not DICTD_DB_LIST.is_file()):
        rc = _run_step([*sudo, "dictdconfig", "-w"], dry_run=dry_run, color=c)
        if rc != 0:
            return rc

    # Ensure dictd is running (supports both systemd and WSL SysV init)
    probe = probe_dictd()
    if not probe.reachable or missing_pkgs:
        has_systemd = Path("/run/systemd/system").is_dir() and bool(
            shutil.which("systemctl")
        )
        if has_systemd:
            action = "restart" if probe.reachable else "enable"
            cmd = (
                [*sudo, "systemctl", "restart", "dictd"]
                if action == "restart"
                else [*sudo, "systemctl", "enable", "--now", "dictd"]
            )
            rc = _run_step(cmd, dry_run=dry_run, color=c)
        elif shutil.which("service"):
            verb = "restart" if probe.reachable else "start"
            rc = _run_step([*sudo, "service", "dictd", verb], dry_run=dry_run, color=c)
        elif Path("/etc/init.d/dictd").is_file():
            verb = "restart" if probe.reachable else "start"
            rc = _run_step([*sudo, "/etc/init.d/dictd", verb], dry_run=dry_run, color=c)
        else:
            sys.stderr.write(
                _c(WARN, "Could not find systemctl or service to start dictd.", c) + "\n"
            )
            rc = 1
        if rc != 0:
            return rc

    if local_only:
        configure_dictrc("local-only", dry_run=dry_run, color=c)
    elif allow_remote:
        configure_dictrc("allow-remote", dry_run=dry_run, color=c)

    if not dry_run:
        sys.stdout.write("\n")
        return print_status(color=c)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dict-pretty-setup",
        description=(
            "Install, configure, and verify a local offline dictd server "
            "(GCIDE, WordNet, FOLDOC, Jargon File)."
        ),
    )
    parser.add_argument(
        "-s",
        "--status",
        action="store_true",
        help="Show local dictd server health, latency, and installed dictionaries.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print package, service, and config commands without modifying the system.",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Pass -y to apt-get for non-interactive installation.",
    )
    parser.add_argument(
        "--extra",
        action="store_true",
        help="Also install moby-thesaurus, vera, devil, and elements dictionaries.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--local-only",
        action="store_true",
        help="Write ~/.dictrc with 'server localhost' only (zero offline timeout).",
    )
    mode.add_argument(
        "--allow-remote",
        action="store_true",
        help="Write ~/.dictrc with 'server localhost' followed by 'server dict.org'.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.status:
        return print_status()

    return setup_local_server(
        extra=args.extra,
        local_only=args.local_only,
        allow_remote=args.allow_remote,
        yes=args.yes,
        dry_run=args.dry_run,
    )


def run() -> None:
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
