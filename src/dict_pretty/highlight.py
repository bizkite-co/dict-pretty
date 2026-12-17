"""Stateful ANSI syntax highlighter for DICT client (`dict`) output.

Follows verkit visual conventions: borderless layout structured with color,
weight, whitespace, and a `grey23` (ANSI 256 index 237) header band. Every
styled line opens and closes its ANSI attributes before newline so `less -R`
scrolls forward and backward cleanly, and stripping ANSI escapes yields the
exact underlying `dict` text byte-for-byte.
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# ANSI Palette (matches verkit-grey header_background_ansi = \033[48;5;237m)
# ---------------------------------------------------------------------------
RESET = "\033[0m"
HEADER_BG = "\033[48;5;237m"  # verkit.theme.DEFAULT header_style ("on grey23")
HEADER_BOLD = "\033[1;48;5;237m"

DIM = "\033[38;5;243m"
DIM_ITALIC = "\033[3;38;5;244m"

BANNER_PREFIX = "\033[48;5;237;38;5;245m"
BANNER_TITLE = "\033[1;48;5;237;38;5;153m"
BANNER_BADGE = "\033[1;38;5;232;48;5;110m"

HEADWORD = "\033[1;38;5;222m"
IDIOM = "\033[1;38;5;223m"
PRON = "\033[38;5;176m"
POS = "\033[1;38;5;114m"
SENSE = "\033[1;38;5;81m"
SUBSENSE = "\033[1;38;5;74m"

XREF_BRACE = "\033[38;5;66m"
XREF = "\033[4;38;5;117m"

QUOTE = "\033[3;38;5;180m"
TAG = "\033[38;5;215m"
NOTE_LABEL = "\033[1;38;5;215m"
SYN_LABEL = "\033[1;38;5;114m"
ANT_LABEL = "\033[1;38;5;203m"
WARN = "\033[1;38;5;203m"

# ---------------------------------------------------------------------------
# Regexes
# ---------------------------------------------------------------------------
_RE_FOUND = re.compile(r"^(\d+\s+definitions?\s+found)\s*$", re.IGNORECASE)
_RE_NO_DEF = re.compile(r'^(No definitions found for )("[^"]+")(.*)$')
_RE_FROM = re.compile(r"^(From\s+)(.+?)(\s+)(\[[^\]]+\])(:\s*)$")
_RE_LIST_HDR = re.compile(r"^(Databases available:|Strategies available:)\s*$")
_RE_MATCH_LINE = re.compile(r"^([A-Za-z0-9_.-]+):(\s+)(.+)$")
_RE_DB_ROW = re.compile(r"^(\s+)(\S+)(\s+)(\S.*)$")

_RE_WN_POS_SENSE = re.compile(r"^(\s{3,})(n|v|adj|adv|s)(\s+)(\d+:)(?=\s|$)")
_RE_WN_SENSE = re.compile(r"^(\s{3,})(\d+:)(?=\s|$)")
_RE_NUM_SENSE = re.compile(r"^(\s{3,})(\d+\.)(?=\s|$)")
_RE_POS_AFTER_NUM = re.compile(
    r"^(\s+)((?:interj|prep|conj|pron|adj|adv|vt|vi|n|v)\.)(?=\s|$)"
)
_RE_SUBSENSE = re.compile(r"^(\s{4,})(\([a-z0-9]{1,3}\))(?=\s|$)")
_RE_LEADING_DOMAIN = re.compile(r"^(\s*)(\((?:[^()\[\]\n]|\[[^\]]*\]){2,45}\))(?=\s|$)")
_RE_NOTE = re.compile(r"^(\s{3,})(Note:|Syn\.\s*--|Ant\.\s*--|Usage:)")
_RE_GCIDE_IDIOM = re.compile(r"^(\s{4,8})\{([^{}\n]+)\}(?=\s*[,;:]|\s+[a-z])")

_POS_ATOM = (
    r"(?:imp\.?\s*&\s*p\.?\s*p|p\.?\s*pr\.?\s*&\s*vb\.?\s*n|v\.?\s*t|v\.?\s*i"
    r"|vb\.?\s*n|p\.?\s*p|p\.?\s*pr|interj|prep|conj|pron|pref|suff|sing"
    r"|adj|adv|pl|n|v|a)\."
)
_RE_GCIDE_POS_TAIL = re.compile(
    rf"(,\s*)({_POS_ATOM}(?:(?:\s*[,&]\s*|\s+&\s+){_POS_ATOM})*)(\s*)$"
)
_RE_GCIDE_HW_TOKEN = re.compile(
    r"(\\[^\\\n]+\\)"
    r"|(\((?:[^()\[\]\n]|\[[^\]]*\])+\))"
    r"|(,\s*)"
)

_RE_GCIDE_PRON = re.compile(r"\\[^\\\n]+\\")
_RE_ANGLE_TAG = re.compile(r"<[A-Za-z][A-Za-z0-9 ,./_-]{0,44}>")
_RE_SLASH_PRON = re.compile(r"/[A-Za-z0-9'ˌˈəɪʊɛæɑɔʌɜː.-]{1,30}/(?=\s|[.,;:)\]]|$)")
_RE_DATE_STAMP = re.compile(r"\(\d{4}-\d{2}-\d{2}\)\s*$")
_RE_ATTRIB = re.compile(r"(--[A-Z0-9][A-Za-z0-9 .,'():;-]{1,40}\.?)\s*$")
_RE_CUE = re.compile(r"\b(?:See also|Compare|Cf\.|q\.v\.|viz\.|e\.g\.|i\.e\.)(?=\s|$)")
_RE_SYN_KEY = re.compile(r"\b(syn:|ant:|also:|see:|pert:)", re.IGNORECASE)
_RE_ANSI = re.compile(r"\033\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    """Remove ANSI SGR escape sequences from `text`."""
    return _RE_ANSI.sub("", text)


def split_gcide_headword_line(body: str) -> tuple[str, str]:
    """Split a GCIDE headword line (after the 2 leading spaces) into (header, rest)."""
    in_bslash = False
    paren_depth = 0
    for i, ch in enumerate(body):
        if ch == "\\":
            in_bslash = not in_bslash
        elif not in_bslash:
            if ch == "(":
                paren_depth += 1
            elif ch == ")" and paren_depth > 0:
                paren_depth -= 1
            elif ch == "[" and paren_depth == 0:
                return body[:i], body[i:]
    return body, ""


def format_gcide_header(header: str) -> str:
    """Highlight a GCIDE headword header (`Word \\Pron\\ (phon), n.`)."""
    pos_suffix = ""
    m_pos = _RE_GCIDE_POS_TAIL.search(header)
    if m_pos:
        comma, pos_text, trailing_ws = m_pos.groups()
        pos_suffix = f"{DIM}{comma}{RESET}{POS}{pos_text}{RESET}{trailing_ws}"
        header = header[: m_pos.start()]

    out: list[str] = []
    pos = 0
    for m in _RE_GCIDE_HW_TOKEN.finditer(header):
        if m.start() > pos:
            chunk = header[pos : m.start()]
            out.append(f"{HEADWORD}{chunk}{RESET}" if chunk.strip() else chunk)
        bslash_pron, paren_pron, comma = m.groups()
        if bslash_pron:
            out.append(f"{PRON}{bslash_pron}{RESET}")
        elif paren_pron:
            out.append(f"{PRON}{paren_pron}{RESET}")
        elif comma:
            out.append(f"{DIM}{comma}{RESET}")
        pos = m.end()

    if pos < len(header):
        tail = header[pos:]
        out.append(f"{HEADWORD}{tail}{RESET}" if tail.strip() else tail)

    return "".join(out) + pos_suffix


def classify_bracket(text: str, start: int) -> str:
    """Classify a `[...]` span starting at `text[start] == '['`."""
    depth = 0
    end = min(len(text), start + 600)
    close_idx = -1
    for i in range(start, end):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                close_idx = i
                break

    inner = text[start + 1 : close_idx if close_idx != -1 else end].strip()
    inner_flat = " ".join(inner.split())
    low = inner_flat.lower()

    if low.startswith(("1913 webster", "webster 1913")):
        return "webster"
    if low.startswith(("syn:", "ant:", "also:", "see:", "pert:")):
        return "syn"
    if close_idx != -1 and len(inner_flat) <= 28 and ";" not in inner_flat:
        return "tag"
    return "etym"


class BlockHighlighter:
    """Stateful highlighter for a single `From ... [db]:` definition block."""

    def __init__(self, db: str) -> None:
        self.db = db.lower()
        self.brace_depth = 0
        self.bracket_depth = 0
        self.bracket_kind = "etym"
        self.quote_char: str | None = None
        self.in_blockquote = False
        self.prev_blank = True
        self.seen_headword = False

    def reset_spans(self) -> None:
        self.brace_depth = 0
        self.bracket_depth = 0
        self.quote_char = None
        self.in_blockquote = False

    def _bracket_style(self) -> str:
        return TAG if self.bracket_kind == "tag" else DIM

    def highlight_block(self, lines: list[str]) -> list[str]:
        """Highlight all lines in a definition block."""
        full_text = "\n".join(lines)
        offsets: list[int] = []
        acc = 0
        for line in lines:
            offsets.append(acc)
            acc += len(line) + 1

        return [
            self._highlight_line(line, full_text, offsets[idx])
            for idx, line in enumerate(lines)
        ]

    def _highlight_line(self, line: str, full_text: str, line_offset: int) -> str:
        if not line.strip():
            self.reset_spans()
            self.prev_blank = True
            return line

        stripped_l = line.lstrip(" ")
        indent_len = len(line) - len(stripped_l)
        indent = line[:indent_len]

        in_span = (
            self.brace_depth > 0
            or self.bracket_depth > 0
            or self.quote_char is not None
        )

        if not in_span:
            # 1. Headword line (exactly 2 spaces indent)
            if indent_len == 2 and (not self.seen_headword or self.db == "gcide"):
                self.seen_headword = True
                self.in_blockquote = False
                self.prev_blank = False
                if self.db == "gcide" and (
                    "\\" in stripped_l or "[" in stripped_l or "," in stripped_l
                ):
                    hdr, rest = split_gcide_headword_line(stripped_l)
                    rest_hl = (
                        self._scan_inline(rest, full_text, line_offset + 2 + len(hdr))
                        if rest
                        else ""
                    )
                    return f"  {format_gcide_header(hdr)}{rest_hl}"
                return f"  {HEADWORD}{stripped_l}{RESET}"

            # 2. GCIDE indented literary block quotations (10+ spaces after a blank line)
            if self.db == "gcide":
                if (
                    self.prev_blank
                    and indent_len >= 10
                    and not stripped_l.startswith(("[", "(", "{"))
                ):
                    self.in_blockquote = True
                elif self.in_blockquote and (
                    indent_len < 8 or stripped_l.startswith(("[1913", "[Webster"))
                ):
                    self.in_blockquote = False

                if self.in_blockquote:
                    self.prev_blank = False
                    m_attr = _RE_ATTRIB.search(stripped_l)
                    if m_attr:
                        q_part = stripped_l[: m_attr.start()]
                        a_part = stripped_l[m_attr.start() :]
                        q_hl = f"{QUOTE}{q_part}{RESET}" if q_part else ""
                        return f"{indent}{q_hl}{DIM}{a_part}{RESET}"
                    if indent_len >= 36:
                        return f"{indent}{DIM}{stripped_l}{RESET}"
                    return f"{indent}{QUOTE}{stripped_l}{RESET}"

            self.prev_blank = False

            # 3. Line-start sense numbers, POS tags, sub-senses, idioms, notes
            prefix_out, consumed = self._match_line_prefix(line)
            if consumed > 0:
                rest = line[consumed:]
                return prefix_out + self._scan_inline(
                    rest, full_text, line_offset + consumed
                )
        else:
            self.prev_blank = False

        return indent + self._scan_inline(
            stripped_l, full_text, line_offset + indent_len
        )

    def _match_line_prefix(self, line: str) -> tuple[str, int]:
        m = _RE_WN_POS_SENSE.match(line)
        if m:
            ws1, pos_tag, ws2, num = m.groups()
            out = f"{ws1}{POS}{pos_tag}{RESET}{ws2}{SENSE}{num}{RESET}"
            end = m.end()
            m_dom = _RE_LEADING_DOMAIN.match(line[end:])
            if m_dom:
                d_ws, dom = m_dom.groups()
                out += f"{d_ws}{TAG}{dom}{RESET}"
                end += m_dom.end()
            return out, end

        m = _RE_WN_SENSE.match(line)
        if m:
            ws1, num = m.groups()
            out = f"{ws1}{SENSE}{num}{RESET}"
            end = m.end()
            m_dom = _RE_LEADING_DOMAIN.match(line[end:])
            if m_dom:
                d_ws, dom = m_dom.groups()
                out += f"{d_ws}{TAG}{dom}{RESET}"
                end += m_dom.end()
            return out, end

        m = _RE_NUM_SENSE.match(line)
        if m:
            ws1, num = m.groups()
            out = f"{ws1}{SENSE}{num}{RESET}"
            end = m.end()
            m_pos = _RE_POS_AFTER_NUM.match(line[end:])
            if m_pos:
                p_ws, pos_tag = m_pos.groups()
                out += f"{p_ws}{POS}{pos_tag}{RESET}"
                end += m_pos.end()
            m_dom = _RE_LEADING_DOMAIN.match(line[end:])
            if m_dom:
                d_ws, dom = m_dom.groups()
                out += f"{d_ws}{TAG}{dom}{RESET}"
                end += m_dom.end()
            return out, end

        m = _RE_SUBSENSE.match(line)
        if m:
            ws1, sub = m.groups()
            out = f"{ws1}{SUBSENSE}{sub}{RESET}"
            end = m.end()
            m_dom = _RE_LEADING_DOMAIN.match(line[end:])
            if m_dom:
                d_ws, dom = m_dom.groups()
                out += f"{d_ws}{TAG}{dom}{RESET}"
                end += m_dom.end()
            return out, end

        m = _RE_NOTE.match(line)
        if m:
            ws1, label = m.groups()
            return f"{ws1}{NOTE_LABEL}{label}{RESET}", m.end()

        if self.db == "gcide":
            m = _RE_GCIDE_IDIOM.match(line)
            if m:
                ws1, phrase = m.groups()
                return (
                    f"{ws1}{XREF_BRACE}{{{RESET}{IDIOM}{phrase}{RESET}{XREF_BRACE}}}{RESET}",
                    m.end(),
                )

        return "", 0

    def _scan_inline(self, seg: str, full_text: str, base_offset: int) -> str:
        if not seg:
            return ""

        out: list[str] = []
        i = 0
        n = len(seg)

        while i < n:
            ch = seg[i]

            if self.brace_depth > 0:
                start = i
                while i < n and seg[i] not in "{}":
                    i += 1
                if i > start:
                    out.append(f"{XREF}{seg[start:i]}{RESET}")
                if i < n:
                    if seg[i] == "{":
                        self.brace_depth += 1
                        out.append(f"{XREF_BRACE}{{{RESET}")
                    else:
                        self.brace_depth -= 1
                        out.append(f"{XREF_BRACE}}}{RESET}")
                    i += 1
                continue

            if self.quote_char is not None:
                start = i
                while i < n and seg[i] != self.quote_char and seg[i] != "{":
                    i += 1
                if i > start:
                    out.append(f"{QUOTE}{seg[start:i]}{RESET}")
                if i < n:
                    if seg[i] == "{":
                        self.brace_depth = 1
                        out.append(f"{XREF_BRACE}{{{RESET}")
                        i += 1
                    else:
                        out.append(f"{QUOTE}{seg[i]}{RESET}")
                        self.quote_char = None
                        i += 1
                continue

            if self.bracket_depth > 0:
                bstyle = self._bracket_style()
                if ch == "[":
                    self.bracket_depth += 1
                    out.append(f"{bstyle}[{RESET}")
                    i += 1
                    continue
                if ch == "]":
                    self.bracket_depth -= 1
                    out.append(f"{bstyle}]{RESET}")
                    i += 1
                    continue
                if ch == "{":
                    self.brace_depth = 1
                    out.append(f"{XREF_BRACE}{{{RESET}")
                    i += 1
                    continue
                if self.bracket_kind == "syn":
                    m_sk = _RE_SYN_KEY.match(seg, i)
                    if m_sk:
                        lbl = m_sk.group(1)
                        low = lbl.lower()
                        lstyle = (
                            SYN_LABEL
                            if low == "syn:"
                            else ANT_LABEL
                            if low == "ant:"
                            else TAG
                        )
                        out.append(f"{lstyle}{lbl}{RESET}")
                        i = m_sk.end()
                        continue

                start = i
                while i < n and seg[i] not in "[]{}":
                    if self.bracket_kind == "syn" and _RE_SYN_KEY.match(seg, i):
                        break
                    i += 1
                if i > start:
                    out.append(f"{bstyle}{seg[start:i]}{RESET}")
                continue

            prev_ch = seg[i - 1] if i > 0 else " "

            if ch == "{":
                self.brace_depth = 1
                out.append(f"{XREF_BRACE}{{{RESET}")
                i += 1
                continue

            if ch == "\\":
                m_bp = _RE_GCIDE_PRON.match(seg, i)
                if m_bp:
                    out.append(f"{PRON}{m_bp.group(0)}{RESET}")
                    i = m_bp.end()
                    continue

            if ch == "[" and not prev_ch.isalnum():
                self.bracket_kind = classify_bracket(full_text, base_offset + i)
                self.bracket_depth = 1
                out.append(f"{self._bracket_style()}[{RESET}")
                i += 1
                continue

            if ch == "“":
                self.quote_char = "”"
                out.append(f"{QUOTE}“{RESET}")
                i += 1
                continue
            if (
                ch == '"'
                and (prev_ch.isspace() or prev_ch in "(;:,-")
                and i + 1 < n
                and not seg[i + 1].isspace()
            ):
                self.quote_char = '"'
                out.append(f'{QUOTE}"{RESET}')
                i += 1
                continue

            if ch == "<":
                m_at = _RE_ANGLE_TAG.match(seg, i)
                if m_at:
                    out.append(f"{TAG}{m_at.group(0)}{RESET}")
                    i = m_at.end()
                    continue

            if ch == "/" and (prev_ch.isspace() or prev_ch == "("):
                m_sp = _RE_SLASH_PRON.match(seg, i)
                if m_sp:
                    out.append(f"{PRON}{m_sp.group(0)}{RESET}")
                    i = m_sp.end()
                    continue

            if ch == "(":
                m_dt = _RE_DATE_STAMP.match(seg, i)
                if m_dt:
                    out.append(f"{DIM}{m_dt.group(0)}{RESET}")
                    i = m_dt.end()
                    continue

            if ch == "-" and i + 1 < n and seg[i + 1] == "-" and prev_ch.isspace():
                m_at = _RE_ATTRIB.match(seg, i)
                if m_at:
                    out.append(f"{DIM}{seg[i:]}{RESET}")
                    break

            if not prev_ch.isalnum() and ch in "SCqvei":
                m_cue = _RE_CUE.match(seg, i)
                if m_cue:
                    out.append(f"{DIM_ITALIC}{m_cue.group(0)}{RESET}")
                    i = m_cue.end()
                    continue

            start = i
            i += 1
            while i < n:
                if seg[i] in "{\\[\"“<(-SCqvei/":
                    break
                i += 1
            out.append(seg[start:i])

        return "".join(out)


def highlight_dict_output(text: str) -> str:
    """Highlight complete `dict` output (definitions, matches, suggestions, lists)."""
    if not text:
        return text

    lines = text.splitlines()
    out: list[str] = []

    current_db: str | None = None
    block_lines: list[str] = []
    in_list_section = False

    def flush_block() -> None:
        nonlocal block_lines
        if current_db is not None and block_lines:
            hl = BlockHighlighter(current_db)
            out.extend(hl.highlight_block(block_lines))
        elif block_lines:
            out.extend(block_lines)
        block_lines = []

    for line in lines:
        m_from = _RE_FROM.match(line)
        if m_from:
            flush_block()
            in_list_section = False
            from_kw, title, sp, bracket_db, colon_tail = m_from.groups()
            current_db = bracket_db[1:-1]
            out.append(
                f"{BANNER_PREFIX}{from_kw}{RESET}"
                f"{BANNER_TITLE}{title}{sp}{RESET}"
                f"{BANNER_BADGE}{bracket_db}{RESET}"
                f"{BANNER_PREFIX}{colon_tail}{RESET}"
            )
            continue

        if line and not line.startswith(" "):
            flush_block()
            current_db = None

            m_found = _RE_FOUND.match(line)
            if m_found:
                out.append(f"{DIM_ITALIC}{m_found.group(1)}{RESET}")
                continue

            m_nodef = _RE_NO_DEF.match(line)
            if m_nodef:
                p1, word, p2 = m_nodef.groups()
                p2_hl = f"{DIM}{p2}{RESET}" if p2 else ""
                out.append(f"{WARN}{p1}{RESET}{HEADWORD}{word}{RESET}{p2_hl}")
                continue

            m_lh = _RE_LIST_HDR.match(line)
            if m_lh:
                in_list_section = True
                out.append(f"{HEADER_BOLD}{m_lh.group(1)}{RESET}")
                continue

            m_match = _RE_MATCH_LINE.match(line)
            if m_match:
                db_name, ws, words = m_match.groups()
                out.append(f"{POS}{db_name}{RESET}{DIM}:{RESET}{ws}{SENSE}{words}{RESET}")
                continue

            if line.startswith(("No match", "Cannot connect", "Invalid ")):
                out.append(f"{WARN}{line}{RESET}")
                continue

            out.append(line)
            continue

        if current_db is not None:
            block_lines.append(line)
            continue

        if in_list_section:
            m_row = _RE_DB_ROW.match(line)
            if m_row:
                ws1, key, ws2, desc = m_row.groups()
                out.append(f"{ws1}{SENSE}{key}{RESET}{ws2}{desc}")
                continue

        out.append(line)

    flush_block()
    trailing_nl = "\n" if text.endswith("\n") else ""
    return "\n".join(out) + trailing_nl
