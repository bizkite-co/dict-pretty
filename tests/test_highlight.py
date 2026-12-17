from __future__ import annotations

import re

from dict_pretty.highlight import (
    ANT_LABEL,
    BANNER_BADGE,
    HEADWORD,
    IDIOM,
    POS,
    PRON,
    QUOTE,
    SENSE,
    SUBSENSE,
    SYN_LABEL,
    TAG,
    XREF,
    highlight_dict_output,
    strip_ansi,
)

SAMPLE_OUTPUT = """4 definitions found

From The Collaborative International Dictionary of English v.0.48 [gcide]:

  Banc \\Banc\\, Bancus \\Ban"cus\\, Bank \\Bank\\ (b[a^][ng]k), n. [OF. banc,
     LL. bancus. See {Bank}, n.]
     1. A bench; a tribunal or court. [Obs.]
        [1913 Webster]

              They cast up a bank against the city. --2 Sam. xx.
                                                    15.
        [1913 Webster]

     5. (Mining)
        (a) The face of the coal at which miners are working.
        (b) A deposit of ore or coal, worked by excavations above
            water level.

     6. (A["e]ronautics) The lateral inclination of an
        a["e]roplane as it rounds a curve; as, a bank of 45[deg]
        is easy.
        [Webster 1913 Suppl.]

     {In banc}, {In banco} (the ablative of bancus), in full court.

From WordNet (r) 3.0 (2006) [wn]:

  fast
      adv 1: quickly or rapidly; "how fast can he get here?";
             "ran as fast as he could" [syn: {fast}, {tight}]
      adj 1: (used of timepieces) indicating a time ahead; "my
             watch is fast" [ant: {slow}]

From The Free On-line Dictionary of Computing (30 December 2018) [foldoc]:

  foo

     <jargon> /foo/ A sample name for {error detection and
     correction}.  See also {bar}.

     (1996-05-19)

From The Jargon File (version 4.4.7, 29 Dec 2003) [jargon]:

  magic

      1. adj. [very common] As yet unexplained; compare {
      automagically} and “Any sufficiently advanced technology is
      indistinguishable from {magic}.”
"""


def test_exact_text_preservation_and_balanced_per_line_ansi() -> None:
    highlighted = highlight_dict_output(SAMPLE_OUTPUT)
    assert strip_ansi(highlighted) == SAMPLE_OUTPUT

    for line in highlighted.splitlines():
        opens = len(re.findall(r"\033\[(?!0m)[0-9;]*m", line))
        resets = line.count("\033[0m")
        assert opens == resets, f"Unbalanced ANSI escapes on line: {line!r}"


def test_key_semantic_tokens_highlighted() -> None:
    hl = highlight_dict_output(SAMPLE_OUTPUT)

    # Database badges
    assert f"{BANNER_BADGE}[gcide]" in hl
    assert f"{BANNER_BADGE}[wn]" in hl
    assert f"{BANNER_BADGE}[foldoc]" in hl
    assert f"{BANNER_BADGE}[jargon]" in hl

    # Headwords, pronunciations, POS
    assert f"{HEADWORD}Banc " in hl
    assert f"{PRON}\\Banc\\" in hl
    assert f"{PRON}(b[a^][ng]k)" in hl
    assert f"{POS}n." in hl
    assert f"{HEADWORD}fast" in hl
    assert f"{PRON}/foo/" in hl

    # Senses, sub-senses, domain tags, idioms
    assert f"{SENSE}1." in hl
    assert f"{SENSE}1:" in hl
    assert f"{SUBSENSE}(a)" in hl
    assert f"{SUBSENSE}(b)" in hl
    assert f"{TAG}(Mining)" in hl
    assert f'{TAG}(A["e]ronautics)' in hl
    assert f"{TAG}<jargon>" in hl
    assert f"{IDIOM}In banc" in hl

    # Mid-word GCIDE escapes must remain plain definition text (not split as bracket tags)
    assert 'an\n        a["e]roplane as it rounds' in strip_ansi(hl)
    assert 'a["e]roplane as it rounds a curve; as, a bank of 45[deg]' in hl

    # Multi-line cross-references, quotes, and syn/ant blocks
    assert f"{XREF}error detection and" in hl
    assert f"{XREF}correction" in hl
    assert f"{XREF}automagically" in hl
    assert f"{SYN_LABEL}syn:" in hl
    assert f"{ANT_LABEL}ant:" in hl
    assert f"{QUOTE}how fast can he get here?" in hl
    assert f"{QUOTE}They cast up a bank against the city. " in hl

    # Sub-sense continuation line ("water level.") must not be misclassified as blockquote
    assert "            water level." in hl


def test_matches_and_database_lists() -> None:
    no_def = (
        'No definitions found for "exmple", perhaps you mean:\n'
        "gcide:  Example\n"
        "wn:  example\n"
    )
    hl = highlight_dict_output(no_def)
    assert strip_ansi(hl) == no_def
    assert f'{HEADWORD}"exmple"' in hl
    assert f"{POS}gcide" in hl
    assert f"{SENSE}Example" in hl

    dbs = (
        "Databases available:\n"
        "  gcide      The Collaborative International Dictionary of English v.0.48\n"
        "  wn         WordNet (r) 3.0 (2006)\n"
    )
    hl_dbs = highlight_dict_output(dbs)
    assert strip_ansi(hl_dbs) == dbs
    assert f"{SENSE}gcide" in hl_dbs
    assert f"{SENSE}wn" in hl_dbs
