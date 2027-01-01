"""LocalAgent Relay. GitHub issues -> text-only Ollama. Ctrl+C stops."""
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

OLLAMA_URL = os.environ.get("LOCALAGENT_URL", "http://127.0.0.1:11434").rstrip("/")
REPO = os.getenv("LOCALAGENT_REPO", "")
BASE = "repos/" + REPO
MODEL = ""
ROOT = Path(os.getenv("LOCALAGENT_PROJECT") or ".").expanduser().resolve()
OUT = Path.home() / ".local/state/localagent-relay/queues" / hashlib.sha256(
    json.dumps([REPO, str(ROOT), OLLAMA_URL]).encode()).hexdigest()
STATUS = "LocalAgent Relay | Model queue"
MARK = "<!-- localagent-queue-v4 -->"


def selected_files(value):
    if not value:
        return ()
    paths = tuple(value.split(","))
    for path in paths:
        if not re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+[.](?:py|ini|toml|md)", path):
            raise ValueError("Use relative source paths without wildcards")
    return paths


FILES = selected_files(os.getenv("LOCALAGENT_FILES", ""))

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
        print("Check gh auth status and Issues access.", flush=True)
        raise RuntimeError("GitHub")
    return json.loads(result.stdout)

def verify():
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][.A-Za-z0-9_-]*", REPO):
        raise SystemExit("Set LOCALAGENT_REPO to your personal OWNER/PRIVATE-QUEUE")
    user = github("user")
    repo = github(BASE)
    if (user["login"].lower() != REPO.split("/")[0].lower() or repo["full_name"] != REPO
            or repo["visibility"] != "private" or not repo["has_issues"]):
        raise SystemExit("Use your own private repository with Issues enabled.")
    return user["id"]

def ollama(route, data=None):
    req = Request(OLLAMA_URL + "/api/" + route,
                  data=json.dumps(data).encode() if data else None,
                  headers={"Content-Type": "application/json"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=230 if data else 5) as r:
        return json.loads(r.read(2_000_000))

def status():
    return "\n\n".join([MARK, "LocalAgent Relay v4.1", datetime.now(timezone.utc).isoformat(timespec="seconds")])


def prompt(issue):
    if issue["title"] == "RELAY CHECK":
        return "Reply with exactly OK."
    if issue["title"] in ("RELAY TASK", "RELAY DRAFT"):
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
    marker = "<!-- localagent-draft " + version + " -->"
    folder = OUT / "drafts-v2"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder:
        raise SystemExit("Invalid output directory.")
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
        raise SystemExit("Invalid file.")
    if not file.exists():
        print(f"Relay • draft #{n}", flush=True)
        answer = ollama("generate", dict(model=MODEL, stream=False, think=False,
            system="Write an offline draft for human review. Synthetic examples only. No secrets, personal data, real cases or tools. You have no project access.",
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
        body = "Draft withheld for local review."
    else:
        fence = "`" * max(4, 1 + max(map(len, re.findall(r"`+", result)), default=0))
        body = (f"**Draft #{n} • for review** · version `{digest(result)[:16]}`\n\n"
                f"{fence}text\n{result}\n{fence}\n\n"
                "Review manually. No automatic deployment.")
    if verify() != uid:
        raise SystemExit("Account changed")
    current = github(path)
    if ("pull_request" in current or current["user"]["id"] != uid or
            current["id"] != issue["id"] or current["state"] != "open" or
            current["title"] != "RELAY DRAFT" or prompt(current) != question or posted()):
        return False
    github(path + "/comments", "POST", body=marker + "\n" + body)
    done.touch(mode=0o600)
    print(f"Comment #{n} saved.", flush=True)
    return True

def cycle(controller=None):
    uid = verify()
    issues = [i for i in github(BASE + "/issues?state=open&per_page=100&sort=updated")
              if "pull_request" not in i and i["user"]["id"] == uid]
    if controller:
        controller.process(issues, uid)
    message = status() if not controller else controller.panel(status())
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
        if i["title"] == "RELAY DRAFT":
            try:
                if draft(i, uid, question):
                    break
            except Exception as exc:
                print("Draft", i["number"], type(exc).__name__, flush=True)
            continue
        n = int(i["number"])
        target = OUT / f"issue-{n}.txt"
        if not target.exists():
            print("Ollama", n, flush=True)
            answer = ollama("generate", dict(model=MODEL, stream=False, think=False,
                system="Give a text-only draft. No tools, personal data or real cases. Use synthetic examples. You have no filesystem access.",
                prompt=question, options=dict(num_ctx=32768, num_predict=3000, temperature=0.2)))
            result = answer["response"].strip()
            if not answer.get("done") or not result or answer.get("done_reason") == "length":
                raise ValueError("Incomplete response")
            if i["title"] == "RELAY CHECK" and result.rstrip(".") != "OK":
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
        print("Local output", target, flush=True)
        break

def main(controller):
    os.umask(0o077)
    verify()
    if not ROOT.is_dir():
        raise SystemExit("Missing project directory")
    OUT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if OUT.resolve() != OUT or OUT.stat().st_mode & 0o077:
        raise SystemExit("Check private state directory")
    lock = (OUT / "lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Queue worker already running.")
    try:
        while True:
            start = time.monotonic()
            try:
                cycle(controller)
            except FileNotFoundError:
                raise SystemExit("Check gh installation and paths.")
            except Exception as exc:
                print("Error", type(exc).__name__, "Retrying next cycle.", flush=True)
            time.sleep(max(5, (60 if controller else 300) - (time.monotonic() - start)))
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    raise SystemExit("Run relay.py instead")
