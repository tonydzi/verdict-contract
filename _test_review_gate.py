#!/usr/bin/env python3
"""Tests for examples/review_gate.py: the verdict must be judged on the reviewer's RAW bytes.

Run:  python3 _test_review_gate.py     (exit 0 = green)

Each case drives review_gate.py with a fake reviewer that emits exact bytes, and compares
the exit status with find_verdict() on the same bytes decoded strictly (no newline
translation), and checks the gate echoes those bytes unchanged. Reading the reply in text
mode turns CRLF and a lone CR into LF first, so what the gate showed and judged was no
longer what the reviewer wrote. (We found no input where that flips the verdict today;
the guarantee is byte identity, so it stays true if the parser changes.)
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import verdict_contract as vc  # noqa: E402

GATE = os.path.join(HERE, "examples", "review_gate.py")
S = b"===VERDICT=== "
CASES = {
    "lf approve": b"ok\n" + S + b"APPROVE\n",
    "crlf approve": b"ok\r\n" + S + b"APPROVE\r\n",
    "lone cr before sentinel": b"ok\r" + S + b"APPROVE\n",
    "trailing blank line": b"ok\n" + S + b"APPROVE\n\n",
    "request changes": b"bug\n" + S + b"REQUEST_CHANGES\n",
    "no verdict": b"looks fine\n",
}


def gate(data):
    # the fake reviewer writes the exact bytes; repr() keeps them intact through the shell
    code = "import sys;sys.stdout.buffer.write(%r)" % (data,)
    reviewer = '"%s" -c "%s"' % (sys.executable, code)
    if os.name == "nt":
        reviewer = '"%s" -c "%s"' % (sys.executable, code.replace('"', '\\"'))
    p = subprocess.run([sys.executable, GATE, reviewer],
                       input=b"diff --git a/x b/x\n+y\n", capture_output=True)
    return p.returncode, p.stdout


def gate_diff(diff, env_extra):
    # the fake reviewer prints the hex of every byte it received on stdin
    code = "import sys;print(sys.stdin.buffer.read().hex())"
    reviewer = '"%s" -c "%s"' % (sys.executable, code)
    env = dict(os.environ, **env_extra)
    p = subprocess.run([sys.executable, GATE, reviewer], input=diff,
                       capture_output=True, env=env)
    return p.returncode, p.stdout, p.stderr


def main():
    bad = 0
    for name, data in CASES.items():
        want = vc.exit_code(vc.find_verdict(data.decode("utf-8")))
        got, out = gate(data)
        # the gate must show the reviewer's bytes untouched (CRLF and lone CR kept), so a
        # caller that hashes what it printed hashes what the reviewer wrote
        ok = got == want and out.startswith(data)
        bad += not ok
        print("%s %-26s want %d got %d" % ("ok  " if ok else "FAIL", name, want, got))
    got, _ = gate(b"\xff\xfe" + S + b"APPROVE\n")
    ok = got == 1
    bad += not ok
    print("%s %-26s want 1 got %d" % ("ok  " if ok else "FAIL", "invalid utf-8", got))
    # The diff on stdin must reach the reviewer byte for byte whatever the locale encoding.
    env = {"PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}
    for name, diff in (("utf-8 diff d0 90", b"+\xd0\x90\n"), ("utf-8 diff cafe", b"+caf\xc3\xa9\n")):
        got, out, _ = gate_diff(diff, env)
        ok = got == 4 and diff.hex().encode() in out
        bad += not ok
        print("%s %-26s want 4 got %d" % ("ok  " if ok else "FAIL", name, got))
    got, out, err = gate_diff(b"+\xff\xfe\n", env)
    ok = (got == 1 and b"Traceback" not in err and err.count(b"\n") == 1
          and b"diff is not valid UTF-8" in err)
    bad += not ok
    print("%s %-26s want 1 got %d" % ("ok  " if ok else "FAIL", "invalid utf-8 diff", got))
    # A failed reviewer must be visible on stderr, without changing the exit code.
    p = subprocess.run([sys.executable, GATE, "no-such-reviewer-cli-xyz --model x"],
                       input=b"+y\n", capture_output=True)
    ok = p.returncode == 4 and b"reviewer command exited" in p.stderr and p.stderr.strip() != b""
    bad += not ok
    print("%s %-26s want 4 got %d" % ("ok  " if ok else "FAIL", "missing reviewer", p.returncode))
    code = "import sys;sys.stderr.write('auth error: not logged in');sys.exit(7)"
    reviewer = '"%s" -c "%s"' % (sys.executable, code)
    p = subprocess.run([sys.executable, GATE, reviewer], input=b"+y\n", capture_output=True)
    ok = (p.returncode == 4 and b"auth error: not logged in" in p.stderr
          and b"review_gate: reviewer command exited 7" in p.stderr)
    bad += not ok
    print("%s %-26s want 4 got %d" % ("ok  " if ok else "FAIL", "reviewer stderr, exit 7", p.returncode))
    # A blocking review followed by a non-zero reviewer exit still blocks (3).
    code = ("import sys;sys.stdout.write('bug\\n' + %r);sys.stderr.write('boom');sys.exit(9)"
            % (S.decode() + "REQUEST_CHANGES\n"))
    reviewer = '"%s" -c "%s"' % (sys.executable, code)
    p = subprocess.run([sys.executable, GATE, reviewer], input=b"+y\n", capture_output=True)
    ok = p.returncode == 3 and b"exited 9" in p.stderr and b"boom" in p.stderr
    bad += not ok
    print("%s %-26s want 3 got %d" % ("ok  " if ok else "FAIL", "block then exit 9", p.returncode))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
