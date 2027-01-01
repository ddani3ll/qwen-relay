"""Opt-in, owner-confirmed local actions for the private Guardian queue."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import time

import qwen_relay as relay
import review

TTL = 900
ACTIONS = {"RELAY TEST", "RELAY START", "RELAY STOP"}
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}:[A-Za-z0-9][A-Za-z0-9._-]{0,40}")


def resources():
    def ticks():
        values = list(map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:9]))
        return sum(values), sum(values[3:5])

    try:
        total, idle = ticks()
        time.sleep(0.25)
        end, idle_end = ticks()
        cpu = 100 * (1 - (idle_end - idle) / (end - total))
        mem = {line.split(':')[0]: int(line.split()[1])
               for line in Path("/proc/meminfo").read_text().splitlines()
               if line.startswith(("MemTotal:", "MemAvailable:"))}
        used = mem["MemTotal"] - mem["MemAvailable"]
        return f"Kali CPU {cpu:.0f}% · RAM {used/2**20:.1f}/{mem['MemTotal']/2**20:.1f} GiB"
    except (OSError, KeyError, ArithmeticError, ValueError, IndexError):
        return "Kali · brak pomiaru"


def inventory():
    allowed = set(os.environ.get("QWEN_RELAY_MODELS", "qwen4-codex:32k,qwen4:35b-a3b").split(","))
    return {m["name"]: m["digest"] for m in relay.ollama("tags")["models"]
            if m["name"] in allowed and TAG.fullmatch(m["name"])
            and "cloud" not in m["name"].lower() and not m.get("remote_host")
            and not m.get("remote_model") and m.get("details", {}).get("format") == "gguf"
            and re.fullmatch("[a-f0-9]{64}", m["digest"])}


def controller_dir():
    folder = relay.OUT / "control-v3"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.resolve() != folder or folder.stat().st_mode & 0o077:
        raise SystemExit("Sprawdź prywatny katalog control-v3.")
    return folder


def save(path, obj):
    tmp = path.with_name(secrets.token_hex(16))
    with tmp.open("x") as f:
        json.dump(obj, f)
    tmp.replace(path)


def selection():
    path = controller_dir() / "selected"
    return json.loads(path.read_text()) if path.exists() else None


def ready():
    state = selection()
    if not state or inventory().get(state["name"]) != state["digest"]:
        return False
    relay.MODEL = state["name"]
    return True


def panel(base):
    lines = [base.replace("Monitor v2", "Monitor v3"), resources()]
    try:
        models = inventory()
        state = selection()
        active = state["name"] if state and models.get(state["name"]) == state["digest"] else "pauza"
        lines.append("Zadania tekstowe · " + active)
        lines.append("Dostępne · " + (", ".join(sorted(models)) or "brak"))
        for m in relay.ollama("ps")["models"]:
            if m["name"] in models:
                lines.append(f"Załadowany {m['name']} · VRAM {int(m['size_vram'])/2**30:.2f} GiB")
    except Exception:
        lines.append("Ollama · brak pełnych danych")
    return "\n\n".join(lines)


def version(action, name):
    if action == "RELAY TEST":
        files = review.snapshot(relay.ROOT)
        hashes = {p: hashlib.sha256(b).hexdigest() for p, b in files.items()}
        return relay.digest(json.dumps(hashes, sort_keys=True)), files
    return inventory().get(name), None


def execute(action, name, digest, files):
    if action == "RELAY TEST":
        return review.run_tests(relay.ROOT, files, isolated=True)
    start = action == "RELAY START"
    path = controller_dir() / "selected"
    state = selection()
    if start or (state and state["name"] == name):
        save(path, None)
    result = relay.ollama("generate", dict(model=name, stream=False, keep_alive="10m" if start else 0))
    if result.get("done") is not True:
        return "Niepotwierdzony wynik Ollamy."
    for _ in range(5):
        running = [m for m in relay.ollama("ps")["models"] if m["name"] == name]
        if not start and not running:
            return "Model zwolniony."
        if start and any(m.get("digest") == digest for m in running):
            save(path, dict(name=name, digest=digest))
            relay.MODEL = name
            return "Model załadowany i wybrany."
        time.sleep(1)
    return "Nie potwierdzono stanu modelu."


def owned(issue, uid):
    return (issue.get("state") == "open" and "pull_request" not in issue
            and issue["user"]["id"] == uid and issue["title"] in ACTIONS)


def key(issue):
    return [issue[k] for k in ("id", "number", "title", "body")]


def handle(issue, uid):
    if not owned(issue, uid):
        return False
    number = int(issue["number"])
    url = relay.BASE + f"/issues/{number}"
    action = issue["title"]
    name = (issue["body"] or "").strip()
    if action == "RELAY TEST" and name:
        return False
    if action != "RELAY TEST" and not TAG.fullmatch(name):
        return False
    path = controller_dir() / str(int(issue["id"]))
    record = json.loads(path.read_text()) if path.exists() else {}
    if record.get("claimed"):
        if record["key"] == key(issue):
            finish(url, issue, uid, record)
        return False
    if record and time.time() >= record["expires"]:
        return False
    digest, files = version(action, name)
    if not digest:
        return False
    if not record:
        token = secrets.token_hex(8)
        body = (f"{action} {name} · wersja `{digest}`\n\n"
                f"Potwierdź w ciągu 15 min osobnym komentarzem\n\n`ZATWIERDZAM {token}`")
        record = dict(key=key(issue), token=token, digest=digest, expires=time.time()+TTL)
        comment = relay.github(url + "/comments", "POST", body=body)
        record["challenge"] = comment["id"]
        save(path, record)
        return False
    if record["key"] != key(issue) or record["digest"] != digest:
        return False
    comments = relay.github(url + "/comments?per_page=100")
    if len(comments) >= 100:
        return False
    valid = [c for c in comments if c["user"]["id"] == uid and c["updated_at"] == c["created_at"]]
    if not any(c["id"] == record["challenge"] for c in valid):
        return False
    if not any(c["id"] > record["challenge"] and c["body"] == "ZATWIERDZAM " + record["token"]
               for c in valid):
        return False
    if relay.verify() != uid:
        raise SystemExit("Zmiana konta")
    current = relay.github(url)
    if not owned(current, uid) or key(current) != record["key"]:
        return False
    digest, files = version(action, name)
    if digest != record["digest"] or time.time() >= record["expires"]:
        return False
    record.update(claimed=True, result="Przerwano. Sprawdź stan przed ponowieniem.")
    save(path, record)
    try:
        record["result"] = execute(action, name, digest, files)
    except Exception:
        record["result"] = "Błąd działania. Sprawdź stan lokalnie."
    save(path, record)
    finish(url, issue, uid, record)
    return True


def finish(url, issue, uid, record):
    if relay.verify() != uid:
        raise SystemExit("Zmiana konta")
    current = relay.github(url)
    if not owned(current, uid) or key(current) != key(issue):
        return
    message = f"Relay v3 · {record['token']} · {record['result']}"
    if not any(c["user"]["id"] == uid and c["body"] == message
               for c in relay.github(url + "/comments?per_page=100")):
        relay.github(url + "/comments", "POST", body=message)
    relay.github(url, "PATCH", state="closed")


def process(issues, uid):
    for issue in sorted(issues, key=lambda i: i["number"]):
        try:
            if handle(issue, uid):
                break
        except Exception as exc:
            print("Relay v3", issue["number"], type(exc).__name__, flush=True)


if __name__ == "__main__":
    import sys
    relay.main(sys.modules[__name__])
