"""CLI entry point for `dict` and `dict-pretty`."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from dict_pretty import __version__
from dict_pretty.highlight import highlight_dict_output, strip_ansi

_RAW_FLAGS = {
    "-f",
    "--formatted",
    "-r",
    "--raw",
    "-V",
    "--version",
    "-L",
    "--license",
    "--help",
}

_WRAPPER_SENTINEL = "_DICT_PRETTY_ACTIVE"


def _is_dict_pretty_wrapper(path: Path) -> bool:
    """Return True if `path` is a console-script or wrapper for `dict_pretty`."""
    try:
        resolved = path.resolve()
    except OSError:
        return True

    if resolved == Path(__file__).resolve():
        return True

    argv0 = sys.argv[0] if sys.argv else ""
    if argv0:
        try:
            if resolved == Path(argv0).resolve():
                return True
        except OSError:
            pass

    try:
        if resolved.is_relative_to(Path(sys.prefix).resolve()):
            return True
    except (OSError, ValueError):
        pass

    try:
        with resolved.open("rb") as fh:
            head = fh.read(512)
        if head.startswith(b"#!") and (b"dict_pretty" in head or b"dict-pretty" in head):
            return True
    except OSError:
        return False

    return False


def find_real_dict(search_path: str | None = None) -> str:
    """Locate the underlying system `dict` binary, skipping `dict-pretty` wrappers."""
    override = os.environ.get("DICT_BIN")
    if override:
        return override

    if os.environ.get(_WRAPPER_SENTINEL) == "1" and Path("/usr/bin/dict").is_file():
        return "/usr/bin/dict"

    raw_path = search_path if search_path is not None else os.environ.get("PATH", "")
    for entry in raw_path.split(os.pathsep):
        if not entry:
            continue
        candidate = Path(entry) / "dict"
        try:
            if (
                candidate.is_file()
                and os.access(candidate, os.X_OK)
                and not _is_dict_pretty_wrapper(candidate)
            ):
                return str(candidate)
        except OSError:
            continue
    return "/usr/bin/dict"


def parse_wrapper_args(
    argv: list[str],
) -> tuple[str, bool | None, bool, str | None, list[str]]:
    """Parse wrapper-only flags and return (color_mode, pager_pref, stdin_mode, action, dict_args)."""
    color_mode = os.environ.get("DICT_COLOR", "auto").lower()
    if color_mode not in ("auto", "always", "never"):
        color_mode = "auto"
    pager_pref: bool | None = None
    stdin_mode = False
    action: str | None = None
    dict_args: list[str] = []

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            dict_args.extend(argv[i:])
            break
        if arg == "--color":
            color_mode = "always"
        elif arg.startswith("--color="):
            val = arg.split("=", 1)[1].lower()
            if val in ("auto", "always", "never"):
                color_mode = val
        elif arg == "--no-color":
            color_mode = "never"
        elif arg == "--pager":
            pager_pref = True
        elif arg == "--no-pager":
            pager_pref = False
        elif arg == "--highlight-stdin":
            stdin_mode = True
        elif arg == "--pretty-version":
            action = "version"
        elif arg in ("--setup", "--setup-local"):
            action = "setup"
            dict_args.extend(argv[i + 1 :])
            break
        elif arg == "--status":
            action = "status"
            dict_args.extend(argv[i + 1 :])
            break
        else:
            dict_args.append(arg)
        i += 1

    return color_mode, pager_pref, stdin_mode, action, dict_args


def should_use_color(color_mode: str, dict_args: list[str]) -> bool:
    if color_mode == "always":
        return True
    if color_mode == "never":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    if not sys.stdout.isatty():
        return False
    return not any(a in _RAW_FLAGS for a in dict_args)


def count_visual_lines(text: str, width: int) -> int:
    """Estimate wrapped terminal line count (ignoring ANSI escape sequences)."""
    total = 0
    cols = max(width, 20)
    for line in text.splitlines():
        plain_len = len(strip_ansi(line))
        total += max(1, (plain_len + cols - 1) // cols)
    return total


def output_with_optional_pager(text: str, pager_pref: bool | None) -> None:
    """Write highlighted text, spawning `less -RFX` only when output overflows the TTY."""
    if not text:
        return

    if pager_pref is False or not sys.stdout.isatty():
        sys.stdout.write(text)
        sys.stdout.flush()
        return

    pager_cmd = os.environ.get("DICT_PAGER")
    if pager_cmd is not None and pager_cmd.strip() in ("", "cat", "none"):
        sys.stdout.write(text)
        sys.stdout.flush()
        return

    term_size = shutil.get_terminal_size((80, 24))
    if pager_pref is None and count_visual_lines(text, term_size.columns) < max(
        5, term_size.lines - 2
    ):
        sys.stdout.write(text)
        sys.stdout.flush()
        return

    cmd = pager_cmd.split() if pager_cmd else ["less", "-RFX"]
    try:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, text=True)
        proc.communicate(text)
    except (OSError, BrokenPipeError):
        sys.stdout.write(text)
        sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    color_mode, pager_pref, stdin_mode, action, dict_args = parse_wrapper_args(args)

    if action == "version":
        sys.stdout.write(f"dict-pretty {__version__}\n")
        return 0

    if action == "setup":
        from dict_pretty.setup import main as setup_main

        return setup_main(dict_args)

    if action == "status":
        from dict_pretty.setup import main as setup_main

        return setup_main(["--status", *dict_args])

    if stdin_mode:
        raw = sys.stdin.read()
        use_color = color_mode != "never" and (
            color_mode == "always" or not os.environ.get("NO_COLOR")
        )
        rendered = highlight_dict_output(raw) if use_color else raw
        output_with_optional_pager(rendered, pager_pref)
        return 0

    real_dict = find_real_dict()
    if not Path(real_dict).is_file():
        sys.stderr.write(
            f"dict-pretty: system 'dict' client not found at {real_dict}.\n"
            "Run 'dict-pretty-setup' to install dict, dictd, and offline dictionaries.\n"
        )
        return 127

    env = os.environ.copy()
    env[_WRAPPER_SENTINEL] = "1"

    if not should_use_color(color_mode, dict_args):
        os.execve(real_dict, [real_dict, *dict_args], env)

    res = subprocess.run(
        [real_dict, *dict_args],
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
        check=False,
    )

    if res.stderr:
        sys.stderr.write(highlight_dict_output(res.stderr))
        sys.stderr.flush()

    if res.stdout:
        rendered = highlight_dict_output(res.stdout)
        output_with_optional_pager(rendered, pager_pref)

    return res.returncode


def run() -> None:
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
