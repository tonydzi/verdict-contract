# Changelog

## Unreleased

- A UTF-16 report (Windows PowerShell 5.1 `'...' > report.txt`) still exits 1, but `verdict_check.py` now says it looks like UTF-16 and how to save it as UTF-8, in place of a raw codec error. The README quick start names the PowerShell 5.1 command (#19).
- `.pre-commit-hooks.yaml` - a `verdict-contract` pre-commit hook that rejects a committed reviewer report (default `files: (^|/)review.*\.md$`) unless it ends in an explicit APPROVE. `verdict_check.py` now accepts several files in one call (each line prefixed with its file name, exit is the largest per-file code); one file behaves as before. Thanks @Beehtrix (#17), who fixed #2.
- `examples/review_gate.py` now shows a failed reviewer's stderr and exit status. Thanks @Beehtrix (#18), who fixed #11.
- The strict layer and fence stripper now split lines on CR / LF / CRLF only. `str.splitlines()` also broke on VT, FF, FS/GS/RS, NEL, U+2028 and U+2029, so prose on the same visual line as `===VERDICT=== APPROVE` could still read as a clean final APPROVE. Those eight separators now leave the reply AMBIGUOUS, matching a plain space. Thanks @Beehtrix, who fixed #10.
- A report saved with a UTF-8 byte order mark (Windows PowerShell 5.1 `Out-File -Encoding utf8`) now reads the same as one without it, so the README quick start gives `VERDICT: APPROVE` instead of AMBIGUOUS. This also closes a case where a BOM hid the first marker, so a BOM-prefixed report with two APPROVE markers read as APPROVE. Thanks @Beehtrix (#14), who fixed #13.
- `examples/review_gate.py` now reads the diff from stdin as bytes and decodes it strictly as UTF-8, instead of using the locale encoding. A non-ASCII diff used to reach the reviewer as mojibake, or crash with a traceback, when Python ran without UTF-8 mode (Windows code pages). A diff that is not valid UTF-8 now exits 1 with a one-line message. Thanks @Beehtrix (#16), who fixed #12.
- `examples/prompt_guard.py` - checks a prompt before it is sent: `PROMPT_RULE` verbatim, no look-alike verdict format anywhere in it. Thanks @b7n0de (#9), who found the case in #8.

## v0.1.0 - 2026-08-04

First public release. Sanitized from a module that has gated every code review across
a 6-machine agent fleet since 2026-07-21, unchanged since.

- `verdict_contract.py` - `PROMPT_RULE` + strict/weak parser + `exit_code()` gate in
  one file, stdlib only.
- `test_verdict_contract.py` - 42 contract cases plus precedence, fence-desync,
  self-poisoning, loud rendering and exit-code checks. Every case is a counterexample
  produced by a vendor model over seven adversarial review rounds; four of those rounds
  found a real hole in code we already believed was correct.
- `examples/review_gate.py` - wrap any CLI reviewer, verdict reaches the exit status.
- CI on Linux/macOS/Windows x Python 3.9/3.11/3.13, weekly schedule so rot surfaces
  without a push.

Known and deliberate: the weak legacy layer can block but never approve; an APPROVE is
only clean as the single sentinel on the final non-blank line.
