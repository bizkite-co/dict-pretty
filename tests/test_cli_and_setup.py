from __future__ import annotations

import os
from pathlib import Path

from dict_pretty.cli import find_real_dict, main, parse_wrapper_args
from dict_pretty.highlight import strip_ansi
from dict_pretty.setup import (
    configure_dictrc,
    read_configured_servers,
    render_borderless_table,
    scan_local_databases,
)


def test_parse_wrapper_args_strips_wrapper_flags() -> None:
    color, pager, stdin_mode, action, rest = parse_wrapper_args(
        ["--color=always", "--no-pager", "-d", "wn", "fast"]
    )
    assert color == "always"
    assert pager is False
    assert stdin_mode is False
    assert action is None
    assert rest == ["-d", "wn", "fast"]

    _, _, _, action_setup, setup_args = parse_wrapper_args(["--setup", "--dry-run"])
    assert action_setup == "setup"
    assert setup_args == ["--dry-run"]

    _, _, _, action_status, status_args = parse_wrapper_args(["--status"])
    assert action_status == "status"
    assert status_args == []


def test_find_real_dict_skips_dict_pretty_wrappers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("DICT_BIN", raising=False)
    monkeypatch.delenv("_DICT_PRETTY_ACTIVE", raising=False)

    wrapper_dir = tmp_path / "wrapper_bin"
    real_dir = tmp_path / "real_bin"
    wrapper_dir.mkdir()
    real_dir.mkdir()

    fake_wrapper = wrapper_dir / "dict"
    fake_wrapper.write_text(
        "#!/usr/bin/env python3\nfrom dict_pretty.cli import run\nrun()\n",
        encoding="utf-8",
    )
    fake_wrapper.chmod(0o755)

    fake_real = real_dir / "dict"
    fake_real.write_text("#!/bin/sh\necho real\n", encoding="utf-8")
    fake_real.chmod(0o755)

    search_path = f"{wrapper_dir}{os.pathsep}{real_dir}"
    assert find_real_dict(search_path) == str(fake_real)


def test_pretty_version_flag(capsys) -> None:
    rc = main(["--pretty-version"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.startswith("dict-pretty ")


def test_borderless_table_and_dictrc_helpers(tmp_path: Path) -> None:
    tbl = render_borderless_table(
        ["Database", "Entries"],
        [["gcide", "130,000"], ["wn", "147,000"]],
        color=True,
    )
    plain = strip_ansi(tbl)
    assert "Database  Entries" in plain
    assert "gcide     130,000" in plain
    assert "+" not in plain and "│" not in plain

    # Test .dictrc write + backup preservation
    existing = tmp_path / ".dictrc"
    existing.write_text("server custom.example.org\n", encoding="utf-8")

    configure_dictrc("local-only", dry_run=False, color=False, home=tmp_path)
    assert (tmp_path / ".dictrc.dict-pretty.bak").is_file()
    cfg, servers = read_configured_servers(home=tmp_path)
    assert cfg == existing
    assert servers == ["localhost"]

    configure_dictrc("allow-remote", dry_run=False, color=False, home=tmp_path)
    _, servers2 = read_configured_servers(home=tmp_path)
    assert servers2 == ["localhost", "dict.org"]


def test_scan_local_databases(tmp_path: Path) -> None:
    (tmp_path / "wn.index").write_text("a\tA\tB\nb\tC\tD\n", encoding="utf-8")
    (tmp_path / "wn.dict.dz").write_bytes(b"dummy")
    (tmp_path / "orphan.index").write_text("x\tA\tB\n", encoding="utf-8")

    dbs = scan_local_databases(tmp_path)
    assert len(dbs) == 1
    assert dbs[0].name == "wn"
    assert dbs[0].entries == 2
