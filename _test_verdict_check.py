#!/usr/bin/env python3
"""Tests for verdict_check.py: the CLI must hand find_verdict the RAW bytes.

Run:  python3 _test_verdict_check.py     (exit 0 = green)

The byte-fidelity cases are the point. find_verdict's strict layer sees the raw
reply; a CLI that rstrips, or turns CRLF into LF, can flip a verdict. Each such
case compares the CLI against the library on the SAME bytes.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import verdict_contract as vc  # noqa: E402

CLI = os.path.join(HERE, "verdict_check.py")
S = "===VERDICT=== "


def run(data, via_stdin=False):
    if via_stdin:
        p = subprocess.run([sys.executable, CLI, "-"], input=data, capture_output=True)
    else:
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(data)
        try:
            p = subprocess.run([sys.executable, CLI, f.name], capture_output=True)
        finally:
            os.unlink(f.name)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def lib(data):
    return vc.exit_code(vc.find_verdict(data.decode("utf-8")))


CASES = [
    ("clean final-line APPROVE -> 0", b"ok\n" + (S + "APPROVE").encode() + b"\n", 0),
    ("REQUEST_CHANGES -> 3", b"bug\n" + (S + "REQUEST_CHANGES").encode() + b"\n", 3),
    ("REQUEST_CHANGES mid-report -> 3",
     (S + "REQUEST_CHANGES\nmore text\n").encode(), 3),
    ("repeated APPROVE -> 4", (S + "APPROVE\nx\n" + S + "APPROVE\n").encode(), 4),
    ("non-final APPROVE -> 4", (S + "APPROVE\ntrailing prose\n").encode(), 4),
    ("no verdict -> 4", b"looks fine to me\n", 4),
    ("empty file -> 4", b"", 4),
    # UTF-8 BOM, as written by Windows PowerShell 5.1 `Out-File -Encoding utf8` (#13)
    ("BOM + one-line APPROVE -> 0", b"\xef\xbb\xbf" + (S + "APPROVE").encode() + b"\n", 0),
    ("BOM + one-line APPROVE, CRLF -> 0",
     b"\xef\xbb\xbf" + (S + "APPROVE").encode() + b"\r\n", 0),
    ("BOM + one-line REQUEST_CHANGES -> 3",
     b"\xef\xbb\xbf" + (S + "REQUEST_CHANGES").encode() + b"\n", 3),
    ("BOM + non-final APPROVE -> 4",
     b"\xef\xbb\xbf" + (S + "APPROVE").encode() + b"\ntrailing prose\n", 4),
    ("two BOMs + one-line APPROVE -> 4",
     b"\xef\xbb\xbf\xef\xbb\xbf" + (S + "APPROVE").encode() + b"\n", 4),
    ("BOM mid-file before the sentinel -> 4",
     b"ok\n\xef\xbb\xbf" + (S + "APPROVE").encode() + b"\n", 4),
    ("UTF-16 LE BOM stays an error -> 1",
     b"\xff\xfe" + (S + "APPROVE").encode("utf-16-le"), 1),
]


def main():
    fails = []
    for name, data, want in CASES:
        for stdin in (False, True):
            rc, _ = run(data, stdin)
            if rc != want:
                fails.append("%s [%s]: got %s want %s" % (
                    name, "stdin" if stdin else "file", rc, want))
    # Byte fidelity: same bytes in, same verdict as the library, whatever the
    # whitespace. Includes forms where normalising WOULD change the answer.
    base = ("ok\n" + S + "APPROVE").encode()
    fidelity = [
        ("LF end", base + b"\n"),
        ("no trailing newline", base),
        ("trailing blank line", base + b"\n\n"),
        ("CRLF endings", base.replace(b"\n", b"\r\n") + b"\r\n"),
        ("CRLF + blank", base.replace(b"\n", b"\r\n") + b"\r\n\r\n"),
        ("trailing spaces", base + b"   \n"),
        ("lone CR before sentinel", b"ok\r" + (S + "APPROVE").encode() + b"\n"),
        ("lone CR after APPROVE line", base + b"\rmore\n"),
    ]
    for name, data in fidelity:
        want = lib(data)
        for stdin in (False, True):
            rc, _ = run(data, stdin)
            if rc != want:
                fails.append("fidelity %s [%s]: cli %s != lib %s" % (
                    name, "stdin" if stdin else "file", rc, want))
    # Printed line is the library's verdict_line.
    rc, out = run(base + b"\n")
    if vc.verdict_line(base.decode() + "\n") not in out:
        fails.append("stdout lacks verdict_line: %r" % out)
    # Usage / script errors use 1 or 2, never a verdict code.
    for args in ([], ["a", "b"], ["/nonexistent/file"]):
        p = subprocess.run([sys.executable, CLI] + args, capture_output=True)
        if p.returncode not in (1, 2):
            fails.append("args %r -> %s, want 1 or 2" % (args, p.returncode))
    # Several files in one call (pre-commit): any non-APPROVE blocks, and the
    # blocking verdict is named in the output next to its file name.
    ok_md, rc_md, vague_md, bad_md = ("review-ok.md", "review-rc.md",
                                      "review-vague.md", "review-bad.md")
    reports = {ok_md: (S + "APPROVE\n").encode(), rc_md: (S + "REQUEST_CHANGES\n").encode(),
               vague_md: b"looks fine to me\n", bad_md: b"\xff\xfe"}
    with tempfile.TemporaryDirectory() as d:
        paths = {}
        for name, data in reports.items():
            paths[name] = os.path.join(d, name)
            with open(paths[name], "wb") as f:
                f.write(data)
        multi = [  # (files, want exit, blocking file, text its line must carry)
            ([ok_md, ok_md], 0, None, None),
            ([ok_md, rc_md], 3, rc_md, "REQUEST_CHANGES"),
            ([rc_md, ok_md], 3, rc_md, "REQUEST_CHANGES"),
            ([ok_md, vague_md], 4, vague_md, "(not stated)"),
            ([ok_md, bad_md], 1, None, None),
        ]
        for names, want, blocker, text in multi:
            p = subprocess.run([sys.executable, CLI] + [paths[n] for n in names],
                               capture_output=True)
            out = p.stdout.decode("utf-8", "replace")
            if bad_md in names and paths[bad_md] not in p.stderr.decode("utf-8", "replace"):
                fails.append("multi %r: unreadable report not named on stderr: %r" % (
                    names, p.stderr))
            if p.returncode != want:
                fails.append("multi %r -> %s, want %s" % (names, p.returncode, want))
            if blocker and (paths[blocker] + ": VERDICT: " + text) not in out:
                fails.append("multi %r: no '<file>: VERDICT: %s' line: %r" % (
                    names, text, out))
    # UTF-16 (Windows PowerShell 5.1 `'...' > report.txt`): still exit 1 and no
    # verdict line, but stderr is one line that names the file and says UTF-16,
    # not a raw codec error (#19).
    utf16 = [("UTF-16LE", b"\xff\xfe" + (S + "APPROVE\r\n").encode("utf-16-le")),
             ("UTF-16BE", b"\xfe\xff" + (S + "APPROVE\r\n").encode("utf-16-be"))]
    with tempfile.TemporaryDirectory() as d:
        for label, data in utf16:
            path = os.path.join(d, "report.txt")
            with open(path, "wb") as f:
                f.write(data)
            p = subprocess.run([sys.executable, CLI, path], capture_output=True)
            err = p.stderr.decode("utf-8", "replace")
            if p.returncode != 1 or p.stdout:
                fails.append("%s file -> exit %s, stdout %r; want 1 and no verdict" % (
                    label, p.returncode, p.stdout))
            if "UTF-16" not in err or path not in err or "Set-Content" not in err:
                fails.append("%s file: hint lacks UTF-16, the file name or the fix: %r" % (
                    label, err))
            if "codec" in err or len(err.splitlines()) != 1:
                fails.append("%s file: want one line and no raw codec error: %r" % (label, err))
            p = subprocess.run([sys.executable, CLI, "-"], input=data, capture_output=True)
            err = p.stderr.decode("utf-8", "replace")
            if p.returncode != 1 or "UTF-16" not in err or "<stdin>" not in err:
                fails.append("%s stdin -> exit %s, stderr %r" % (label, p.returncode, err))
    # Other invalid UTF-8 keeps the codec error: the hint is for a UTF-16 mark only.
    p = subprocess.run([sys.executable, CLI, "-"], input=b"ok \xff\xfe\n", capture_output=True)
    err = p.stderr.decode("utf-8", "replace")
    if p.returncode != 1 or "UTF-16" in err or "codec" not in err:
        fails.append("invalid UTF-8 without a UTF-16 mark -> exit %s, stderr %r" % (
            p.returncode, err))
    rc, _ = run(b"\xff\xfe bad utf8\n")
    if rc not in (1, 2):
        fails.append("invalid UTF-8 -> %s, want 1 or 2 (never a verdict)" % rc)
    if fails:
        print("FAIL (%d):" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1
    print("OK - %d verdict cases x file/stdin, %d byte-fidelity cases, "
          "multi-file, usage errors" % (len(CASES), len(fidelity)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
