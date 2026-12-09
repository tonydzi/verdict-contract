#!/usr/bin/env python3
"""Fail a CI job unless a reviewer report ends in an explicit APPROVE.

Usage:
    python verdict_check.py <report-file> [<report-file> ...]
    some-reviewer ... | python verdict_check.py -

With several files (pre-commit passes every staged report in one call) each
line is prefixed with "<file>: " and the exit is the largest per-file code, so
any non-APPROVE blocks. With one file the output is unchanged.

Prints verdict_line(report) and exits with exit_code(find_verdict(report)):
    0  APPROVE            (the only exit that lets a job pass)
    3  REQUEST_CHANGES
    4  AMBIGUOUS, or no verdict stated
    1  could not read the report (missing file, not valid UTF-8)
    2  usage error

Byte fidelity is the whole point. find_verdict() judges APPROVE on the RAW
reply: the sentinel must be the only one AND sit on the final non-blank raw
line. So this CLI reads BYTES and decodes them strictly as UTF-8, with no
strip, no CRLF->LF translation (no text mode, no universal newlines) and no
re-encoding. A lone CR before the sentinel is APPROVE on the raw bytes and
stays APPROVE when it is turned into LF (universal newlines); only deleting
the CR gives AMBIGUOUS. Reading bytes keeps the judged bytes identical to the
bytes a caller hashes or echoes.
Invalid UTF-8 is an error (exit 1), never a guess.

Used by action.yml in this repo; stdlib only. Callers that hash the report
(for a signed receipt, say) should hash the same bytes this reads.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verdict_contract import exit_code, find_verdict, verdict_line  # noqa: E402


def check(path):
    """Return (printable verdict line, exit code) for one report path or '-'."""
    name = "<stdin>" if path == "-" else path
    raw = b""
    try:
        if path == "-":
            raw = sys.stdin.buffer.read()
        else:
            with open(path, "rb") as f:
                raw = f.read()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            # A UTF-16 byte order mark. Still exit 1 and still no decoding (byte
            # fidelity); only say what the file is and how to write it as UTF-8.
            target = "the report" if path == "-" else path
            print("verdict_check: cannot read report %s: it looks like UTF-16 "
                  "(Windows PowerShell 5.1 '>' writes this); save it as UTF-8, e.g. "
                  "replace `> %s` with `| Set-Content -Path %s -Encoding utf8`"
                  % (name, target, target), file=sys.stderr)
        else:
            print("verdict_check: cannot read report %s: %s" % (name, e), file=sys.stderr)
        return None, 1
    return verdict_line(text), exit_code(find_verdict(text))


def printable(text):
    """Escape what stdout's encoding cannot hold, so a file name never aborts a batch."""
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    return text.encode(enc, "backslashreplace").decode(enc)


def main(argv):
    paths = argv[1:]
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    worst = 0
    for path in paths:
        line, code = check(path)
        if line is not None:
            print(printable(line if len(paths) == 1 else "%s: %s" % (path, line)))
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
