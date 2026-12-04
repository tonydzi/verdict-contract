#!/usr/bin/env python3
"""Wrap ANY CLI code reviewer in the verdict contract, in ~40 lines.

The reviewer can be Codex, Claude Code, Grok, a local model, curl to an API --
anything that takes a prompt on stdin and writes a review to stdout. What this
example shows is the part people usually get wrong: the prompt side and the
parser side must come from the SAME module, and the verdict must reach the
process exit status.

Usage:
    git diff | python3 review_gate.py 'codex exec --model gpt-5'
    git diff | python3 review_gate.py 'claude -p'

Exit codes:
    0  APPROVE            -- no blocking issues, safe for automation to proceed
    3  REQUEST_CHANGES    -- blocking issues found
    4  AMBIGUOUS / none   -- the model broke the contract; a human must read it
    1  the diff or the reviewer output is not valid UTF-8 (never guessed at)
    2  usage error

Byte fidelity: the reviewer's stdout is captured as BYTES and decoded strictly as
UTF-8, with no newline translation (text=True would turn CRLF and a lone CR into LF
before find_verdict sees them). No case where that flips the exit code was found (see the
PR and _test_review_gate.py), but the bytes you hash or echo must be the bytes the reviewer
sent, so we read bytes; see verdict_check.py).
"""
import subprocess
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from verdict_contract import PROMPT_RULE, find_verdict, verdict_line, exit_code

TASK = (
    "You are reviewing a diff. Report only MED/HIGH issues: correctness bugs, "
    "security holes, data loss, silent failure. Be specific -- file, line, and "
    "the concrete input that breaks it. Do not report style.\n\n"
    # The contract instruction is IMPORTED, never retyped. Retyping it is how the
    # two sides drift apart, and a drifted contract fails silently.
    + PROMPT_RULE
)


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    # Bytes, decoded strictly as UTF-8: sys.stdin.read() would use the locale encoding.
    try:
        diff = sys.stdin.buffer.read().decode("utf-8")
    except UnicodeDecodeError as e:
        print("review_gate: diff is not valid UTF-8: %s" % e, file=sys.stderr)
        return 1
    if not diff.strip():
        # An empty diff is not a failed review: there was nothing to object to.
        print("empty diff - nothing to review")
        return 0

    prompt = TASK + "\n\n--- DIFF ---\n" + diff
    proc = subprocess.run(argv[1], shell=True, input=prompt.encode("utf-8"),
                          capture_output=True)
    # Make a failed reviewer visible: its stderr and exit status go to our stderr.
    # This never changes our exit code (see the comment before the return below).
    if proc.stderr:
        sys.stderr.flush()
        sys.stderr.buffer.write(proc.stderr)
        sys.stderr.buffer.flush()
    if proc.returncode != 0:
        print("review_gate: reviewer command exited %d" % proc.returncode, file=sys.stderr)
    try:
        report = proc.stdout.decode("utf-8")
    except UnicodeDecodeError as e:
        print("review_gate: reviewer output is not valid UTF-8: %s" % e, file=sys.stderr)
        return 1

    sys.stdout.flush()
    sys.stdout.buffer.write(proc.stdout)
    sys.stdout.buffer.flush()
    print()
    print("-" * 60)
    print(verdict_line(report))
    # The verdict, not the reviewer's own exit status, decides. A reviewer that
    # crashes after printing a blocking review still blocks; a reviewer that exits
    # 0 having said nothing useful does NOT pass.
    return exit_code(find_verdict(report))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
