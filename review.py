"""Qwen Relay: report local ingestion changes to the private queue only."""
import argparse
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

import qwen_relay as relay

FILES = ("guardian/ingestion.py", "tests/test_ingestion.py")
SECRET = re.compile(
    r"(?i)github_pat_|gh[pousr]_|sk-[a-z0-9]{12}|BEGIN [A-Z ]*PRIVATE KEY|"
    r"bearer\s+\S{8}|(?:password|api[_-]?key|secret|token)\s*[:=]\s*['\"]\S+|"
    r"[\w.+-]+@[\w.-]+\.\w+|https?://[^/\s]+:[^/\s]+@|"
    r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]"
)


def read_local(root, rel):
    path = root / rel
    if path.resolve() != path or path.is_symlink():
        raise ValueError("Symbolic link")
    if not path.exists():
        return None
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 512000:
        raise ValueError("Invalid file")
    return path.read_bytes()


def snapshot(root):
    files = {}
    for pattern in ("guardian/*.py", "tests/*.py", "guardian.py", "pytest.ini",
                    "config/catalogue.toml", "AGENTS.md", "CHANGELOG.md", "README.md"):
        for file in sorted(root.glob(pattern)):
            rel = file.relative_to(root).as_posix()
            data = read_local(root, rel)
            if data is None:
                raise ValueError("File changed")
            files[rel] = data
    if not files:
        raise ValueError("Missing sources")
    return files


def baseline(root):
    if not (root / ".git").exists():
        raise ValueError("Missing git repository")

    def git(*args, check=True):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              timeout=10, check=check)

    head = git("rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if head.returncode == 1:
        return "empty", {}
    head.check_returncode()
    sha = head.stdout.decode().strip()
    old = {}
    for rel in FILES:
        if git("ls-tree", sha, "--", rel).stdout:
            old[rel] = git("show", sha + ":" + rel).stdout
    return sha, old


def changes(files, old):
    chunks = []
    for rel in FILES:
        if files.get(rel) == old.get(rel):
            continue
        lines = list(difflib.unified_diff(
            old.get(rel, b"").decode().splitlines(True),
            files.get(rel, b"").decode().splitlines(True),
            "a/" + rel if rel in old else "/dev/null",
            "b/" + rel if rel in files else "/dev/null"))
        for line in lines:
            chunks.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    diff = "".join(chunks)
    if len(diff.encode()) > 48000 or SECRET.search(diff):
        raise ValueError("Review blocked")
    return diff


def summary(xml, code):
    if code not in (0, 1) or not xml.is_file() or xml.is_symlink() or xml.stat().st_size > 4000000:
        return f"INCOMPLETE (pytest exit {int(code)})"
    cases = list(ET.parse(xml).iter("testcase"))
    counts = {key: sum(c.find(key) is not None for c in cases)
              for key in ("failure", "error", "skipped")}
    ok = len(cases) - sum(counts.values())
    state = "PASS" if code == 0 and ok > 0 and not counts["failure"] and not counts["error"] else "CHECK"
    return (f"{state} | passed {ok} | failed {counts['failure']} | "
            f"errors {counts['error']} | skipped {counts['skipped']} | exit {code}")


def run_tests(root, files, isolated):
    python = root / ".venv/bin/python"
    if not python.is_file():
        raise ValueError("Missing venv")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for rel, data in files.items():
            dest = work / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        report = work / "result.xml"
        args = [str(python), "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "--junitxml=result.xml", "tests"]
        env = dict(PATH="/usr/bin:/bin", HOME=tmp, LANG="C.UTF-8",
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        if isolated:
            if not shutil.which("bwrap", path=env["PATH"]):
                return "INCOMPLETE (missing bubblewrap)"
            args = ["bwrap", "--die-with-parent", "--unshare-all", "--new-session",
                    "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
                    "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
                    "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                    "--ro-bind", str(root / ".venv"), str(root / ".venv"),
                    "--bind", tmp, tmp, "--chdir", tmp] + args
        try:
            result = subprocess.run(args, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=120)
        except subprocess.TimeoutExpired:
            return "INCOMPLETE (timeout)"
        return summary(report, result.returncode)


def review(send=False, watch=False):
    root = relay.ROOT
    files = snapshot(root)
    head, old = baseline(root)
    diff = changes(files, old)
    if not diff:
        print("Brak zmian względem HEAD.", flush=True)
        return
    hashes = {p: hashlib.sha256(b).hexdigest() for p, b in files.items()}
    version = relay.digest(json.dumps([head, hashes], sort_keys=True))
    state = relay.OUT / ("review-" + version + ".sent")
    if send and state.exists():
        print("Raport już przekazany.", flush=True)
        return
    uid = relay.verify() if send else None
    result = run_tests(root, files, watch)
    if snapshot(root) != files or baseline(root)[0] != head:
        raise ValueError("Changed snapshot")
    title = "GUARDIAN REVIEW " + version[:16]
    fence = "`" * max(4, 1 + max(map(len, re.findall(r"`+", diff)), default=0))
    body = (f"**Guardian Intelligence • do recenzji**\n\nWersja `{version}`\n\n"
            f"Baza `{head}` • pytest {result}\n\n{fence}diff\n{diff}\n{fence}")
    if not send:
        print(body)
        return
    if len(body.encode()) > 60000 or relay.verify() != uid:
        raise SystemExit("Stop. Sprawdź raport i konto.")
    existing = relay.github(relay.BASE + "/issues?state=all&per_page=100&sort=created")
    match = next((i for i in existing if i["title"] == title and i["user"]["id"] == uid
                  and "pull_request" not in i and i.get("body") == body), None)
    if not match:
        if relay.verify() != uid:
            raise SystemExit("Zmiana konta")
        match = relay.github(relay.BASE + "/issues", "POST", title=title, body=body)
    print(f"Guardian-Monitor #{int(match['number'])} • {result}", flush=True)
    if not result.startswith("INCOMPLETE"):
        state.touch(mode=0o600)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="Send the report to Guardian-Monitor")
    parser.add_argument("--watch", action="store_true", help="Repeat locally every five minutes with bubblewrap")
    args = parser.parse_args()
    os.umask(0o077)
    relay.OUT.mkdir(parents=True, exist_ok=True)
    with (relay.OUT / "review.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                review(args.send, args.watch)
            except Exception as exc:
                print("Raport wstrzymany:", type(exc).__name__, flush=True)
                if not args.watch:
                    raise SystemExit(1)
            if not args.watch:
                break
            time.sleep(300)
