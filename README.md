# dict-pretty

Syntax-highlighting, auto-paging CLI wrapper for `dict`, paired with one-command provisioning for a fast offline `dictd` dictionary server (`gcide`, `wn`, `foldoc`, `jargon`).

`dict-pretty` is pure Python 3 standard library at runtime—zero external dependencies and near-zero startup latency—while making multi-dictionary lookups effortless to scan.

---

## Install

```bash
uv tool install dict-pretty
```

Or from a local checkout / GitHub directly:

```bash
uv tool install git+https://github.com/bizkite-co/dict-pretty
# or local editable:
uv tool install -e ~/repos/dict-pretty
```

`uv tool install` places `dict`, `dict-pretty`, and `dict-pretty-setup` in `~/.local/bin`. Ensure `~/.local/bin` precedes `/usr/bin` on `PATH`, and `dict <word>` automatically uses `dict-pretty`.

---

## Quick Offline Server Setup (`dictd`)

Set up the local `127.0.0.1:2628` `dictd` server and core offline dictionaries on Debian, Ubuntu, or WSL2:

```bash
dict-pretty-setup
```

What `dict-pretty-setup` installs and configures:

| Package | Database | Content |
| :--- | :--- | :--- |
| `dict` | — | System DICT protocol client (`/usr/bin/dict`) |
| `dictd` | — | Local DICT daemon on `127.0.0.1:2628` (<1 ms lookups) |
| `dict-gcide` | `gcide` | Collaborative International Dictionary of English |
| `dict-wn` | `wn` | WordNet 3.0 lexical database (senses, `syn:`, `ant:`) |
| `dict-foldoc` | `foldoc` | Free On-line Dictionary of Computing |
| `dict-jargon` | `jargon` | The Jargon File (hacker slang & computing folklore) |

Useful setup flags:

```bash
dict-pretty-setup --status       # Inspect daemon health, latency, and installed databases
dict-pretty-setup --dry-run      # Preview commands without modifying the system
dict-pretty-setup --extra        # Also install moby-thesaurus, vera, devil, and elements
dict-pretty-setup --local-only   # Write ~/.dictrc with 'server localhost' (zero offline delay)
dict-pretty-setup --allow-remote # Prefer localhost, fall back to dict.org
```

Both `systemctl` and WSL2/container `service dictd start` init environments are supported automatically.

---

## Visual Hierarchy for Fast Scanning

- **Database banners**: Subtle `grey23` header band + high-contrast `[gcide]`, `[wn]`, `[foldoc]`, `[jargon]` badge so dictionary boundaries stand out while scrolling.
- **Headwords & parts of speech**: **Bold gold** headwords (and GCIDE `{Idiom}` sub-entries), **magenta** pronunciations (`\Ex*am"ple\`, `(b[a^][ng]k)`, `/foo/`), and **bold green** POS tags (`n.`, `v. t.`, `adj`, `adv`).
- **Sense anchors**: **Bold bright cyan** sense numbers (`1:`, `2:`, `1.`, `(a)`) and **amber** domain/register labels (`(Mining)`, `(used of timepieces)`, `<jargon>`, `[Obs.]`, `[very common]`).
- **Definitions vs. sample sentences**: Core definition prose stays in your terminal's default foreground; inline usage quotes (`"..."`, `“...”`) and GCIDE indented literary quotations render in **italic warm sand** so your eye can skip examples instantly.
- **Cross-references & relations**: Multi-line `{cross-references}` in **underlined sky cyan**, `[syn: ...]` in **bold green**, and `[ant: ...]` in **bold coral**.
- **Decluttered metadata**: Multi-line GCIDE etymologies, `[1913 Webster]` stamps, `--Author.` attributions, and FOLDOC date stamps are dimmed while keeping nested `{cross-references}` highlighted.

---

## CLI Usage & Flags

All standard `dict` flags (`-d wn`, `-m`, `-s prefix`, `-D`, `-S`, etc.) work unchanged:

```bash
dict fast                 # Highlighted definitions across all databases
dict -d wn run            # Query WordNet only
dict -m -s lev exmple     # Fuzzy match with Levenshtein strategy
dict --status             # Check local dictd server status & installed databases
dict --setup              # Shortcut for dict-pretty-setup
```

### Wrapper Options & Environment Variables

- `--color={auto,always,never}` / `--no-color` (or `DICT_COLOR=auto|always|never`, `NO_COLOR=1`)
- `--pager` / `--no-pager` (or `DICT_PAGER="less -RFX"`; set `DICT_PAGER=cat` to disable)
- `DICT_BIN=/usr/bin/dict` — explicit path to underlying `dict` client

**Smart auto-paging & pipe safety:**
- Short definitions that fit in the current terminal print directly without launching a pager.
- Multi-screen definitions automatically open in `less -RFX` so you start at definition #1 instead of the bottom of scrollback (`j`/`k` to scroll, `/` to search, `q` to quit).
- Piping or redirecting (`dict fast | grep ...`, `dict -f ...`, `dict -r ...`) bypasses formatting and execs `/usr/bin/dict` directly, preserving exact output and exit codes.

---

## Release (`verkit`)

Versioning and tagging are managed with [verkit](https://github.com/bizkite-co/verkit):

```bash
mise run install
mise run test
mise run lint
mise run release patch   # or minor / major
```

For the initial `0.1.0` tag (without bumping `pyproject.toml`), run `uv run verkit tag`. Pushing a `v*` tag triggers `.github/workflows/publish.yml` to test, build, and publish to PyPI via Trusted Publishing.
