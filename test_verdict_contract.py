#!/usr/bin/env python3
"""The verdict CONTRACT test: structure, not shape-guessing.

The original regression cases below were reproduced live against a
shape-guessing parser, across seven rounds of adversarial review by two
independent vendor models. The line-ending section adds generated token
sequences and an explicit CR regression case.

Run:  python3 test_verdict_contract.py     (exit 0 = green)
"""
import itertools
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import verdict_contract as vc  # noqa: E402

A, R = "APPROVE", "REQUEST_CHANGES"
AMB = "AMBIGUOUS"


# --- strict sentinel: the contract itself, decoration-tolerant, whole-line only.
# These are appended as the FINAL line of a fake review (APPROVE is only valid there).
STRICT = [
    ("===VERDICT=== APPROVE", A),
    ("===VERDICT=== REQUEST_CHANGES", R),
    ("===VERDICT===APPROVE", A),                     # no space
    ("**===VERDICT=== APPROVE**", A),                # bolded by the model
    ("> ===VERDICT=== REQUEST_CHANGES", R),          # blockquoted
    ("=== VERDICT === approve", A),                  # spacing + case
    ("==VERDICT== REQUEST CHANGES", R),              # fewer '=', space in value
    ("===VERDICT=== REQUEST-CHANGES.", R),           # hyphen + trailing dot
]

# --- weak legacy layer: old-style prose verdicts, sentinel absent -----------------
# Blocking reads still block (safe direction) ...
WEAK_BLOCKS = [
    "VERDICT: REQUEST_CHANGES",
    "## VERDICT: REQUEST_CHANGES",                   # seen live from a real reviewer
    "## Verdict — REQUEST CHANGES",                  # em dash + case + space
    "- VERDICT: REQUEST_CHANGES",
    "VERDICT: `REQUEST_CHANGES`",                    # backticked value: a silent miss before
]
# ... but an approve stated only in loose prose NEVER approves -- it goes AMBIGUOUS.
# This kills the false-approve class ("Example output: ..." shipped as a real OK).
WEAK_APPROVES_TO_AMB = [
    "VERDICT: APPROVE",
    "**Verdict:** APPROVE",
    "> VERDICT: APPROVE",
    "verdict: approve",
    "Example output: VERDICT: APPROVE",              # vendor counterexample (false approve)
    "I almost wrote VERDICT: APPROVE but changed my mind.",
]

# --- explicit AMBIGUOUS: the model marked a verdict but broke the contract --------
AMBIGUOUS_CASES = [
    "===VERDICT=== REJECT",                          # value outside the enum
    "===VERDICT=== APPROVE_WITH_NITS",               # enum is closed, no suffixes
    "===VERDICT=== LGTM",
    "End with VERDICT: APPROVE or VERDICT: REQUEST_CHANGES",  # old-prompt echo: both weak
    "## VERDICT: APPROVE\n\nOn reflection: VERDICT: REQUEST_CHANGES\n",  # mixed prose
    # A valid APPROVE must not win over a broken sentinel: junk poisons every
    # approve, and junk DETECTION must be broader than value validation (a
    # malformed "REJECT!" still has to count as a sentinel).
    "===VERDICT=== APPROVE\n===VERDICT=== REJECT",
    "===VERDICT=== LGTM\n===VERDICT=== APPROVE",
    "===VERDICT=== REJECT!\n===VERDICT=== APPROVE",
    "===VERDICT=== REJECT!",
    "===VERDICT===",                                 # bare marker, no value
    # ... and APPROVE is only clean as ONE sentinel on the FINAL non-blank line:
    "===VERDICT=== APPROVE\nActually, this has a serious bug.",
    "Looking at the tests, e.g.\n===VERDICT=== APPROVE\n\nI still think this "
    "needs changes for the unknown-sentinel bug.",
    "===VERDICT=== APPROVE\n\n===VERDICT=== APPROVE",             # repeated
    # The strict layer reads RAW lines, so a fenced/quoted APPROVE with no clean
    # final sentinel is a broken contract (loud), never a silent nothing:
    "```\n===VERDICT=== APPROVE\n```\nI disagree with the quoted example.",
    "Example:\n```\n===VERDICT=== APPROVE\n(the model forgot the closing fence)",
]

# --- nothing verdict-like at all -> None (rendered LOUD) --------------------------
NONE_CASES = [
    "The VERDICT is below.",
    "- see the VERDICT line at the end",
    "I could not decide; no verdict given.",
    "I refuse to give a VERDICT\nAPPROVE would be wrong",   # the newline-glue bug
    "see VERDICT\nREQUEST_CHANGES later maybe",             # ditto, blocking side
    "===VERDICT=== <value>",                                # PROMPT_RULE echo is inert
    "```diff\n+VERDICT: REQUEST_CHANGES\n```\nThat diff line is fine.",   # cited diff
    "VERDICT: APPROVE_WITH_NITS",                    # weak layer: \b keeps suffixes out
]

# --- line endings: normalising a reply must not change its exit code ---------------
# A bounded version of the 4,851,294-sequence search from issue #1: every sequence of
# 1 to 3 of these blocks that contains a CR is judged raw and after CRLF -> LF, then
# lone CR -> LF. The parser splits on CR/LF/CRLF only (same set as this normalisation),
# so both must give the same exit code. Deleting CR instead of turning it into LF, or
# splitting the raw reply at LF only, makes some of these sequences flip.
BLOCKS = ["ok", "\r", "\n", "\r\n", "===VERDICT===", " ", "APPROVE", "REQUEST_CHANGES",
          "```", "VERDICT:", "\t", "**", "> ", "# "]
# Two of the 14 blocks hold a CR, so 14**k - 12**k sequences of length k contain one.
CR_SEQUENCES = sum(14 ** k - 12 ** k for k in (1, 2, 3))   # 2 + 52 + 1016 = 1070


def main():
    fails = []

    # --- 1. the four outcomes ------------------------------------------------------
    for raw, want in STRICT:
        got = vc.find_verdict("# Review\n\nsome findings\n\n" + raw + "\n")
        if got != want:
            fails.append("strict: %r -> %r, want %r" % (raw, got, want))
    for raw in WEAK_BLOCKS:
        got = vc.find_verdict("findings\n" + raw)
        if got != R:
            fails.append("weak-block: %r -> %r, want %r" % (raw, got, R))
    for raw in WEAK_APPROVES_TO_AMB:
        got = vc.find_verdict("findings\n" + raw)
        if got != AMB:
            fails.append("weak-approve: %r -> %r, want AMBIGUOUS (never approve weakly)"
                         % (raw, got))
    for raw in AMBIGUOUS_CASES:
        got = vc.find_verdict(raw)
        if got != AMB:
            fails.append("ambiguous: %r -> %r, want AMBIGUOUS" % (raw, got))
    for raw in NONE_CASES:
        got = vc.find_verdict(raw)
        if got is not None:
            fails.append("none: %r misread as %r" % (raw, got))

    # a sentinel beats stray weak matches in the same reply (echo + real verdict)
    both = "the old form was VERDICT: APPROVE\n...\n===VERDICT=== REQUEST_CHANGES"
    if vc.find_verdict(both) != R:
        fails.append("sentinel did not take precedence over weak prose")
    # A strict approve must not erase a legacy blocking verdict.
    # Synthetic counterexample: the old parser returned APPROVE / exit 0.
    for raw in ("Blocking issue: the change deletes existing user data.\n"
                "VERDICT: REQUEST_CHANGES\n===VERDICT=== APPROVE",
                "Final verdict: ===VERDICT=== REQUEST_CHANGES\n"
                "===VERDICT=== APPROVE"):
        got = vc.find_verdict(raw)
        if got != R or vc.exit_code(got) != 3:
            fails.append("strict approve erased a legacy block: %r" % raw)
    quoted_block = ("The obsolete example was:\n```text\n"
                    "VERDICT: REQUEST_CHANGES\n```\n"
                    "===VERDICT=== APPROVE")
    if vc.find_verdict(quoted_block) != R:
        fails.append("strict approval depended on stripping a fenced legacy block")
    # blocking is safe from ANY position and outranks junk/contradiction
    # (the asymmetry is intentional: RC > junk > APPROVE)
    for raw in ("===VERDICT=== REQUEST_CHANGES\nActually it's fine.",
                "===VERDICT=== APPROVE\nwait, no.\n===VERDICT=== REQUEST_CHANGES",
                "===VERDICT=== REQUEST_CHANGES\n===VERDICT=== REJECT",
                "===VERDICT=== REJECT!\n===VERDICT=== REQUEST_CHANGES"):
        if vc.find_verdict(raw) != R:
            fails.append("RC did not win: %r" % raw)
    # LIVE regression: a reviewer quoted a bare ``` INSIDE a ```text block; a
    # fence-tracking strict layer desynced, saw the quoted APPROVE as visible and
    # swallowed the real final REQUEST_CHANGES -> live false approve. The strict
    # layer must read raw lines: the final blocking sentinel wins here, full stop.
    desync = ("1. finding about fences:\n\n   ```text\n   Here is the required format:\n"
              "   ```\n   ===VERDICT=== APPROVE\n   ```\n\nmore findings\n\n"
              "===VERDICT=== REQUEST_CHANGES")
    if vc.find_verdict(desync) != R:
        fails.append("fence desync flipped a real REQUEST_CHANGES (live case)")
    # trailing blank lines after a final APPROVE must not break the position rule
    if vc.find_verdict("review text\n===VERDICT=== APPROVE\n\n  \n") != A:
        fails.append("trailing blanks broke the final-line APPROVE")
    # A UTF-8 BOM (U+FEFF) is an encoding artifact, not model output (Windows
    # PowerShell 5.1 `Out-File -Encoding utf8` writes one). One leading BOM must not
    # change the verdict of a one-line report (#13); it must never make a verdict
    # EASIER to reach than the same text without it, and only the very first
    # character is exempt.
    bom = "\ufeff"
    for raw, want in [
        (bom + "===VERDICT=== APPROVE\n", A),
        (bom + "===VERDICT=== APPROVE", A),
        (bom + "===VERDICT=== REQUEST_CHANGES\n", R),
        (bom + "fine\n===VERDICT=== APPROVE\n", A),
        (bom + "===VERDICT=== REJECT\n", AMB),
        (bom + "===VERDICT=== APPROVE\nmore prose\n", AMB),
        (bom + "===VERDICT=== APPROVE\n===VERDICT=== APPROVE\n", AMB),
        # only ONE leading BOM is stripped, and only at the very start of the text
        (bom + bom + "===VERDICT=== APPROVE\n", AMB),
        ("\n" + bom + "===VERDICT=== APPROVE\n", AMB),
        ("fine\n" + bom + "===VERDICT=== APPROVE\n", AMB),
        (bom, None),
    ]:
        got = vc.find_verdict(raw)
        if got != want:
            fails.append("BOM: %r -> %r, want %r" % (raw, got, want))

    # Exotic separators that str.splitlines() treats as line breaks must NOT turn
    # same-line prose into a clean final APPROVE (#10). A plain space already stays
    # AMBIGUOUS; VT/FF/FS/GS/RS/NEL/U+2028/U+2029 used to return APPROVE.
    for sep in ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
        raw = "Do not end with" + sep + "===VERDICT=== APPROVE"
        got = vc.find_verdict(raw)
        if got != AMB:
            fails.append("exotic split %r -> %r, want AMBIGUOUS (same-line prose)"
                         % (sep, got))
    if vc.find_verdict("Do not end with ===VERDICT=== APPROVE") != AMB:
        fails.append("space before sentinel must stay AMBIGUOUS")
    # Real newlines (LF, CR, CRLF) still put a lone REQUEST_CHANGES on its own line
    # and that still blocks.
    for nl in ("\n", "\r", "\r\n"):
        raw = "findings" + nl + "===VERDICT=== REQUEST_CHANGES"
        if vc.find_verdict(raw) != R:
            fails.append("RC alone after %r did not block" % nl)
        raw_ok = "findings" + nl + "===VERDICT=== APPROVE"
        if vc.find_verdict(raw_ok) != A:
            fails.append("APPROVE alone after %r did not approve" % nl)

    # --- 2. loud rendering + exit-code gate ----------------------------------------
    if "!!" not in vc.verdict_line("no verdict here"):
        fails.append("missing verdict rendered quietly (must be LOUD)")
    if "!!" not in vc.verdict_line("===VERDICT=== REJECT"):
        fails.append("AMBIGUOUS rendered quietly (must be LOUD)")
    if vc.verdict_line("x\n===VERDICT=== APPROVE") != "VERDICT: APPROVE":
        fails.append("clean approve rendered wrong")
    for v, want in ((A, 0), (R, 3), (AMB, 4), (None, 4), ("NOT_STATED", 4)):
        if vc.exit_code(v) != want:
            fails.append("exit_code(%r) != %d" % (v, want))

    # --- 3. the prompt side of the contract ----------------------------------------
    # Self-poisoning guard: our own instruction text must never parse as a verdict.
    if vc.find_verdict(vc.PROMPT_RULE) is not None:
        fails.append("PROMPT_RULE itself parses as a verdict (self-poisoning)")
    # Every shipped example must carry the shared rule rather than reinvent one.
    ex = os.path.join(HERE, "examples", "review_gate.py")
    src = open(ex, encoding="utf-8").read()
    if "PROMPT_RULE" not in src:
        fails.append("examples/review_gate.py does not use the shared PROMPT_RULE")
    if "find_verdict" not in src:
        fails.append("examples/review_gate.py does not use the shared parser")

    # --- 4. line endings -------------------------------------------------------------
    checked = 0
    for k in (1, 2, 3):
        for seq in itertools.product(BLOCKS, repeat=k):
            raw = "".join(seq)
            if "\r" not in raw:
                continue
            checked += 1
            norm = raw.replace("\r\n", "\n").replace("\r", "\n")
            got = vc.exit_code(vc.find_verdict(raw))
            want = vc.exit_code(vc.find_verdict(norm))
            if got != want:
                fails.append("line endings: %r exits %d raw, %d normalised"
                             % (raw, got, want))
    if checked != CR_SEQUENCES:
        fails.append("line endings: %d sequences checked, want %d"
                     % (checked, CR_SEQUENCES))
    # The first sequence that either change named at BLOCKS flips, planted verbatim: a
    # lone CR parts a marker from its value as LF does, so it is a bare marker, not an
    # approve.
    if vc.find_verdict("===VERDICT===\rAPPROVE") != AMB:
        fails.append("a lone CR let a value join a bare marker on one line")

    # --- 5. a failing reviewer is shown, and its blocking reply still blocks ---------
    # Planted verbatim: a reviewer that prints a blocking verdict, writes to stderr and
    # exits non-zero. The gate must surface both and keep exit 3 (never 0, never 4).
    gate = os.path.join(HERE, "examples", "review_gate.py")
    code = ("import sys;sys.stdout.write('bug\\n===VERDICT=== REQUEST_CHANGES\\n');"
            "sys.stderr.write('boom');sys.exit(9)")
    p = subprocess.run([sys.executable, gate, '"%s" -c "%s"' % (sys.executable, code)],
                       input=b"+y\n", capture_output=True)
    if p.returncode != 3:
        fails.append("failed reviewer with a blocking reply exited %d, want 3"
                     % p.returncode)
    if b"boom" not in p.stderr or b"reviewer command exited 9" not in p.stderr:
        fails.append("failed reviewer's stderr/exit status not shown: %r" % p.stderr)

    # --- 6. several reports in one call (pre-commit): one block fails the batch -------
    # An exact REQUEST_CHANGES reply beside an APPROVE must exit 3, and its line must
    # name its own file, in either order and on a legacy (cp1252) stdout.
    with tempfile.TemporaryDirectory() as d:
        ok = os.path.join(d, "review-\u0410.md")
        rc = os.path.join(d, "review-rc.md")
        for path, reply in ((ok, "===VERDICT=== APPROVE\n"),
                            (rc, "Not safe to merge.\n===VERDICT=== REQUEST_CHANGES\n")):
            with open(path, "wb") as f:
                f.write(reply.encode("utf-8"))
        for order in ((ok, rc), (rc, ok)):
            p = subprocess.run([sys.executable, os.path.join(HERE, "verdict_check.py")]
                               + list(order), capture_output=True,
                               env=dict(os.environ, PYTHONIOENCODING="cp1252"))
            out = p.stdout.decode("cp1252", "replace")
            if p.returncode != 3:
                fails.append("multi-report %r exits %d, want 3" % (order, p.returncode))
            # The CLI escapes what the legacy stdout cannot hold, so compare the escaped
            # path: a TMPDIR with non-cp1252 characters must not fail this check.
            shown = rc.encode("cp1252", "backslashreplace").decode("cp1252")
            if (shown + ": VERDICT: REQUEST_CHANGES") not in out:
                fails.append("multi-report: blocking file not named in %r" % out)
        p = subprocess.run([sys.executable, os.path.join(HERE, "verdict_check.py"), ok, ok],
                           capture_output=True,
                           env=dict(os.environ, PYTHONIOENCODING="cp1252"))
        if p.returncode != 0:
            fails.append("two APPROVE reports with a non-cp1252 name exit %d, want 0"
                         % p.returncode)

    if fails:
        print("FAIL (%d):" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    n = len(STRICT) + len(WEAK_BLOCKS) + len(WEAK_APPROVES_TO_AMB) + \
        len(AMBIGUOUS_CASES) + len(NONE_CASES)
    print("OK - %d contract cases (strict/weak/ambiguous/none) plus precedence, "
          "fence-desync, self-poisoning, loud rendering, exit-code gate and %d "
          "line-ending sequences" % (n, checked))
    return 0


if __name__ == "__main__":
    sys.exit(main())
