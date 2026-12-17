# AGENTS.md

dict-pretty: syntax-highlighting, auto-paging wrapper for `dict` and local offline `dictd` server setup (`gcide`, `wn`, `foldoc`, `jargon`).

## Commands
- Setup: `mise run install`
- Test: `mise run test` (`uv run pytest`)
- Lint: `mise run lint` (`uv run ruff check .`)
- Release: `mise run release <patch|minor|major>` (`uv run verkit release ...`; do not hand-edit `version` in `pyproject.toml`)
- First publish of `0.1.0` without bump: `uv run verkit tag`

## Rules
- `verkit` is a dev dependency; runtime `dict-pretty` stays zero-dependency on the Python standard library so `dict` lookups have near-zero startup overhead.
- `verkit release` is the only version bump. Package code reads `__version__` via `importlib.metadata`.
- Visual formatting follows `verkit` rules: borderless tables (`on grey23` ANSI 237 header band, two-space column padding), no ASCII box frames, and per-line balanced ANSI resets for `less -R`.

<!-- verkit:agent-guide -->
## verkit conventions

This project depends on `verkit`. Before touching TUI, theme, style, or
dev-setup code, run `verkit conventions` (or read `verkit/agent_guide.md` in
the installed package). Key rules: vim-style navigation via
`verkit.keys.VIM_BINDINGS`, shared theme via `verkit.theme`, no borders (color
and formatting instead), no buttons (keyboard-driven `BINDINGS` + `Footer`
instead), and local verkit dev override through `mise` only (never in
`pyproject.toml`).
