"""Qwen Relay — Guardian Monitor v2. GitHub issues -> text-only Ollama. Ctrl+C stops."""
import fcntl
import hashlib
import re
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener

OLLAMA_URL = os.environ.get("QWEN_RELAY_URL", "http://127.0.0.1:11434").rstrip("/")
REPO = "TraceGuardianUK/Guardian-Monitor"
BASE = "repos/" + REPO
MODEL = "qwen4-codex:32k"
ROOT = Path.home() / "Projects/Guardian-Intelligence"
OUT = Path.home() / ".local/state/guardian-monitor"
STATUS = "Guardian status"
MARK = "<!-- guardian-monitor-v1 -->"
FILES = ("guardian/ingestion.py", "tests/test_ingestion.py")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def github(path, method="GET", **data):
    cmd = ["gh", "api", "--hostname", "github.com", "-X", method, path]
    if data:
        cmd.extend(["--input", "-"])
    result = subprocess.run(cmd, input=json.dumps(data) if data else "", text=True,
                            capture_output=True, timeout=25)
    if result.returncode:
        print("Błąd gh. Sprawdź gh auth status i dostęp do Issues.", flush=True)
        raise RuntimeError("GitHub")
    return json.loads(result.stdout)

def verify():
    user = github("user")
    repo = github(BASE)
    if (user["login"].lower() != "ddani3ll" or repo["full_name"] != REPO
            or repo["visibility"] != "private" or not repo["has_issues"]):
        raise SystemExit("Stop. Sprawdź konto ddani3ll, prywatność repo i Issues.")
    return user["id"]

def ollama(route, data=None):
    req = Request(OLLAMA_URL + "/api/" + route,
                  data=json.dumps(data).encode() if data else None,
                  headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=230 if data else 5) as r:
        return json.loads(r.read(2_000_000))

def status(include_model=True):
    if include_model:
        try:
            loaded = any(m["name"] == MODEL for m in ollama("ps")["models"])
            model = "załadowany" if loaded else "niezaładowany"
        except Exception:
            model = "brak odpowiedzi"
    lines = [MARK, "Monitor v2 • QWEN DRAFT", datetime.now(timezone.utc).isoformat(timespec="seconds")]
    if include_model:
        lines.append("Qwen • " + model)
    for rel in FILES:
        p = ROOT / rel
        info = "brak"
        if p.is_file() and p.resolve() == p:
            s = p.stat()
            info = f"{s.st_size} B, " + datetime.fromtimestamp(s.st_mtime, timezone.utc).isoformat()
        lines.append(rel + " • " + info)
    return "\n\n".join(lines)

def prompt(issue):
    if issue["title"] == "QWEN CHECK":
        return "Reply with exactly OK."
    if issue["title"] in ("QWEN TASK", "QWEN DRAFT"):
        body = (issue.get("body") or "").strip()
        if 0 < len(body) <= 4000:
            return body
    return None

def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()

def draft(issue, uid, question):
    # No project files, historical results, logs or comments are model inputs.
    n = int(issue["number"])
    version = digest(json.dumps([issue["id"], question]))
    path = BASE + "/issues/" + str(n)
    marker = "<!-- guardian-draft-v2 " + version + " -->"
    folder = OUT / "drafts-v2"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder:
        raise SystemExit("Nieprawidłowy katalog wyników.")
    done = folder / (version + ".sent")
    if done.exists():
        return False

    def posted():
        comments = github(path + "/comments?per_page=100")
        if any(c["user"]["id"] == uid and (c.get("body") or "").startswith(marker)
               for c in comments):
            done.touch(mode=0o600)
            return True
        if len(comments) >= 100:
            raise RuntimeError("Comment limit")
        return False

    if posted():
        return False
    file = folder / f"{n}-{version}.txt"
    if file.is_symlink():
        raise SystemExit("Nieprawidłowy plik.")
    if not file.exists():
        print(f"Qwen • szkic #{n}", flush=True)
        answer = ollama("generate", dict(model=MODEL, stream=False, think=False,
            system="Guardian Intelligence. Write an offline draft for human review. Synthetic examples only. No secrets, personal data, real cases or tools. You have no project access.",
            prompt=question, options=dict(num_ctx=32768, num_predict=3000, temperature=0.2)))
        result = answer["response"].strip()
        if not answer.get("done") or not result or answer.get("done_reason") == "length":
            raise ValueError("Incomplete response")
        tmp = file.with_suffix(".tmp")
        with tmp.open("x", encoding="utf-8") as stream:
            stream.write(result)
        tmp.replace(file)
    else:
        result = file.read_text(encoding="utf-8")
    if len(result) > 40000 or re.search(
        r"(?i)(?:github_pat_|gh[pousr]_|sk-[a-z0-9]{12}|BEGIN [A-Z ]*PRIVATE KEY|bearer\s+\S{8}|[\w.+-]+@[\w.-]+\.\w+|[\x00-\x08\x0b-\x1f])", result):
        body = "Wstrzymano wysyłkę szkicu. Potrzebna lokalna kontrola."
    else:
        fence = "`" * max(4, 1 + max(map(len, re.findall(r"`+", result)), default=0))
        body = (f"**Szkic Qwena #{n} • do recenzji** · wersja `{digest(result)[:16]}`\n\n"
                f"{fence}text\n{result}\n{fence}\n\n"
                "Decyzja Daniela po recenzji w czacie. Brak automatycznego wdrożenia.")
    if verify() != uid:
        raise SystemExit("Zmiana konta")
    current = github(path)
    if ("pull_request" in current or current["user"]["id"] != uid or
            current["id"] != issue["id"] or current["state"] != "open" or
            current["title"] != "QWEN DRAFT" or prompt(current) != question or posted()):
        return False
    github(path + "/comments", "POST", body=marker + "\n" + body)
    done.touch(mode=0o600)
    print(f"Komentarz #{n} zapisany.", flush=True)
    return True

def cycle(controller=None):
    uid = verify()
    issues = [i for i in github(BASE + "/issues?state=open&per_page=100&sort=updated")
              if "pull_request" not in i and i["user"]["id"] == uid]
    if controller:
        controller.process(issues, uid)
    message = status() if not controller else controller.panel(status(False))
    panel = next((i for i in issues if i["title"] == STATUS and
                  (i.get("body") or "").startswith(MARK)), None)
    if panel:
        github(BASE + "/issues/" + str(panel["number"]), "PATCH", body=message)
    else:
        github(BASE + "/issues", "POST", title=STATUS, body=message)
    print(time.ctime(), "Status OK", flush=True)
    if controller and not controller.ready():
        return
    for i in sorted(issues, key=lambda x: x["number"]):
        question = prompt(i)
        if not question:
            continue
        if i["title"] == "QWEN DRAFT":
            try:
                if draft(i, uid, question):
                    break
            except Exception as exc:
                print("Szkic", i["number"], type(exc).__name__, flush=True)
            continue
        n = int(i["number"])
        target = OUT / f"issue-{n}.txt"
        if not target.exists():
            print("Qwen", n, flush=True)
            answer = ollama("generate", dict(model=MODEL, stream=False, think=False,
                system="Guardian Intelligence. Give a text-only draft. No tools, personal data or real cases. Use synthetic examples. You have no filesystem access.",
                prompt=question, options=dict(num_ctx=32768, num_predict=3000, temperature=0.2)))
            result = answer["response"].strip()
            if not answer.get("done") or not result or answer.get("done_reason") == "length":
                raise ValueError("Incomplete response")
            if i["title"] == "QWEN CHECK" and result.rstrip(".") != "OK":
                raise ValueError("Check failed")
            tmp = target.with_suffix(".tmp")
            tmp.write_text(result, encoding="utf-8")
            tmp.replace(target)
        verify()
        path = BASE + "/issues/" + str(n)
        current = github(path)
        if (current["state"] == "open" and current["id"] == i["id"]
                and current["updated_at"] == i["updated_at"]):
            github(path, "PATCH", state="closed")
        print("Wynik lokalny", target, flush=True)
        break

def main(controller=None):
    os.umask(0o077)
    if not ROOT.is_dir():
        raise SystemExit("Brak katalogu Guardian-Intelligence")
    OUT.mkdir(parents=True, exist_ok=True)
    lock = (OUT / "lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Poprzedni monitor działa. Zatrzymaj go przez Ctrl+C i spróbuj ponownie.")
    try:
        while True:
            start = time.monotonic()
            try:
                cycle(controller)
            except FileNotFoundError:
                raise SystemExit("Sprawdź instalację gh oraz ścieżki.")
            except Exception as exc:
                print("Błąd", type(exc).__name__, "Ponowię w kolejnym cyklu.", flush=True)
            time.sleep(max(5, (60 if controller else 300) - (time.monotonic() - start)))
    except KeyboardInterrupt:
        print("Zatrzymano.")


if __name__ == "__main__":
    main()
