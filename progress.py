"""LocalAgent Relay 4.0.0 | Opt-in progress for one local Codex project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
import fcntl

VERSION = "4.0.0"
EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest",
          "PreCompact", "PostCompact", "Stop", "Interrupt", "SessionEnd",
          "PreModelRequest", "PostModelRequest")
END = {"Completed turn", "Interrupted", "Session ended"}
PHASES = END | {"Working", "Testing", "Compacting", "Editing", "Error",
                "Waiting for approval", "Generating", "Running tool"}
TITLE = "LocalAgent Relay | Codex progress"
LIMIT = 4 * 1024 * 1024


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def timestamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def folder(root):
    path = Path.home() / ".local/state/localagent-relay" / digest(str(root))[:20]
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.resolve() != path or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("Unsafe state directory")
    return path


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        json.dump(data, out)
    os.replace(out.name, path)


def read(path):
    if not path.exists():
        return {}
    if path.is_symlink() or path.stat().st_size > LIMIT:
        raise ValueError("Invalid local state")
    return json.loads(path.read_text())


def command_type(tool, cmd):
    if tool == "apply_patch" or re.search(r'(^|[;&|]\s*)(?:apply_patch\b|(?:cat|tee)\s*>|sed\s+-i\b)', cmd):
        return "Editing"
    if tool in ("Bash", "exec_command", "shell") and re.search(
            r'(?:^|&&|;|\|\|)\s*(?:[\w./-]*python[\d.]*\s+-m\s+)?(?:[\w./-]*/)?(?:pytest|unittest)(?:\s|$)', cmd):
        return "Testing"
    return "Running tool"


def outcome(response):
    if isinstance(response, dict):
        output = response.get("output", response.get("stdout", ""))
        code = response.get("exit_code", response.get("returncode"))
        if response.get("success") is False:
            code = 1
    else:
        output, code = response, None
    output = output if isinstance(output, str) else ""
    if code is None:
        match = re.search(r"(?im)^(?:exit code:?|process exited with code)\s*(-?\d+)\b", output)
        code = int(match[1]) if match else None
    return code, output


def update(state, event, now):
    kind = event.get("hook_event_name")
    sid = event.get("session_id")
    if kind not in EVENTS or not isinstance(sid, str) or not sid:
        return state
    owner = digest(sid)
    turn = digest(str(event.get("turn_id") or ""))
    if kind == "UserPromptSubmit" or not state:
        state = dict(owner=owner, turn=turn, start=now if kind == "UserPromptSubmit" else None,
                     compactions=0, tools=0, errors=0, repeats=0, passed=None,
                     phase="Working", files=[], last_file="", model="")
    elif state["owner"] != owner or (event.get("turn_id") and state["turn"] != turn
                                     and kind != "SessionEnd"):
        return state
    if state["phase"] in END and kind != "UserPromptSubmit":
        return state
    state["last"] = now
    if event.get("model") and isinstance(event["model"], str):
        state["model"] = digest(event["model"])
    phase = {"PreCompact": "Compacting", "PostCompact": "Working",
             "PermissionRequest": "Waiting for approval", "Stop": "Completed turn",
             "Interrupt": "Interrupted", "SessionEnd": "Session ended",
             "PreModelRequest": "Generating"}.get(kind, "Working")
    if kind == "PreCompact":
        state["compactions"] += 1
    if kind == "PostModelRequest":
        phase = {"failed": "Error", "cancelled": "Interrupted"}.get(event.get("status"), "Working")
    if kind in ("PreToolUse", "PostToolUse"):
        tool = event.get("tool_name")
        args = event.get("tool_input")
        cmd = args.get("command", "") if isinstance(args, dict) else ""
        cmd = cmd if isinstance(cmd, str) else ""
        action = command_type(tool, cmd)
        if action == "Editing":
            paths = re.findall(r"(?m)^\*\*\* (?:Update|Add|Delete) File: ([^\n]+)", cmd)
            paths += re.findall(r"(?:^|\s)>{1,2}\s*([\w./-]+\.\w+)\b", cmd)
            state["last_file"] = digest(Path(paths[-1]).name) if paths else ""
        if kind == "PreToolUse":
            phase = action
            signature = digest(str(tool) + "\n" + cmd)
            state["repeats"] = state["repeats"] + 1 if cmd and state.get("signature") == signature else 1
            state["signature"] = signature
            state["tools"] += 1
            if action == "Testing":
                state["passed"] = None
        else:
            code, output = outcome(event.get("tool_response"))
            if isinstance(code, int) and code != 0:
                phase = "Error"
            if action == "Testing":
                matches = re.findall(r"(?m)^=*[ \t]*(\d{1,8}) passed\b", output)
                if matches:
                    state["passed"] = int(matches[-1])
            if action == "Editing" and phase != "Error":
                for path in paths[:200]:
                    state["last_file"] = digest(Path(path).name)
                    key = digest(path)
                    if key not in state["files"] and len(state["files"]) < 1000:
                        state["files"].append(key)
    if phase == "Error":
        state["errors"] += 1
    state["phase"] = phase
    return state


def observe(root):
    # The hook never contacts GitHub or runs any tool from the event.
    raw = sys.stdin.buffer.read(LIMIT + 1)
    if len(raw) > LIMIT:
        return
    event = json.loads(raw)
    if Path(event["cwd"]).resolve() != root:
        return
    base = folder(root)
    with (base / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = base / "status.json"
        save(path, update(read(path), event, int(time.time())))


def hook_config(root):
    command = shlex.join([sys.executable, "-I", str(Path(__file__).resolve()), "hook", str(root)])
    return {"hooks": {event: [{"hooks": [{"type": "command", "command": command, "timeout": 2}]}]
                      for event in EVENTS}}


def setup(root):
    directory = root / ".codex"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Refusing symlink")
    path = directory / "hooks.json"
    config = hook_config(root)
    if path.exists():
        if read(path) != config:
            raise ValueError("Existing hooks.json preserved. Use the config command to inspect and merge manually.")
    else:
        with path.open("x") as out:
            json.dump(config, out, indent=2)
    print("Review the project hooks in Codex with /hooks. Start a fresh turn after approval.")


def label(key, allowed):
    for name in allowed:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]{0,79}", name) and digest(name) == key:
            return name
    return "Hidden"


def panel(state, now, models=(), filenames=()):
    rows = ["## Codex CLI", "Updated " + timestamp(now) + " · 30s interval"]
    if not state:
        return "\n\n".join(rows + ["Waiting for the first event. Check /hooks in Codex."])
    phase = state["phase"]
    if phase not in PHASES:
        raise ValueError("Unknown phase")
    age = max(0, now - int(state["last"]))
    stale = age >= 180 and phase not in END
    status = "No recent events" if stale else phase
    elapsed = "Unknown"
    if state["start"] is not None:
        end = state["last"] if phase in END or stale else now
        elapsed = str(max(0, int(end) - int(state["start"]))) + "s"
    warning = "Possible loop" if state["repeats"] >= 4 and phase not in END else "None"
    fields = [
        ("Status", status), ("Last observed phase", phase),
        ("Model", label(state["model"], models)),
        ("Last activity", timestamp(int(state["last"])) + f" ({age}s ago)"),
        ("Turn duration through last update", elapsed),
        ("Tool calls started", int(state["tools"])),
        ("Files seen in edit operations", len(state["files"])),
        ("Current or last edit target", label(state["last_file"], filenames) if state["last_file"] else "Unknown"),
        ("Tests passed (last recognised run)", "Unknown" if state["passed"] is None else int(state["passed"])),
        ("Context compactions", int(state["compactions"])),
        ("Errors observed", int(state["errors"])),
        ("Approval", "Unknown" if stale else "Requested" if phase == "Waiting for approval" else "No pending request observed"),
        ("Repeated call warning", warning)]
    rows.append("| Signal | Value |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in fields))
    rows.append("If the update is older than 90 seconds, treat this panel as offline. A completed turn does not certify success.")
    return "\n\n".join(rows)


def gh(endpoint, method="GET", **payload):
    args = ["gh", "api", "--hostname", "github.com", "-X", method, endpoint]
    if payload:
        args += ["--input", "-"]
    result = subprocess.run(args, input=json.dumps(payload) if payload else "", text=True,
                            capture_output=True, timeout=12, check=True, cwd="/")
    return json.loads(result.stdout)


def publish(repo, marker, body, call=gh):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_][.A-Za-z0-9_-]*", repo):
        raise ValueError("Expected OWNER/REPO")
    base = "repos/" + repo
    info = call(base)
    if info["full_name"] != repo or info["visibility"] != "private" or not info["has_issues"]:
        raise ValueError("Requires the exact name of a private repository with Issues enabled")
    uid = call("user")["id"]
    issues = call(base + "/issues?state=open&per_page=100&sort=updated")
    panel_issue = next((i for i in issues if "pull_request" not in i and i["user"]["id"] == uid
                        and i["title"] == TITLE and (i["body"] or "").startswith(marker)), None)
    if panel_issue:
        num = int(panel_issue["number"])
        call(base + "/issues/" + str(num), "PATCH", body=marker + "\n" + body)
    elif len(issues) < 100:
        num = int(call(base + "/issues", "POST", title=TITLE, body=marker + "\n" + body)["number"])
    else:
        raise ValueError("Panel missing from the first 100 issues. Check the queue.")
    return f"https://github.com/{repo}/issues/{num}"


def watch(args, root):
    base = folder(root)
    with (base / "publisher.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Publisher already running") from None
        marker = "<!-- localagent-progress-v4-" + digest(base.name + args.repo)[:20] + " -->"
        delay = 30
        while True:
            start = time.monotonic()
            body = panel(read(base / "status.json"), int(time.time()), args.model, args.filename)
            try:
                url = publish(args.repo, marker, body)
                print(timestamp(time.time()), url, flush=True)
                delay = 30
            except (subprocess.SubprocessError, json.JSONDecodeError):
                delay = min(delay * 2, 300)
                print(f"GitHub unavailable. Retrying in {delay}s.", flush=True)
            time.sleep(max(1, delay - (time.monotonic() - start)))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["setup", "config", "hook", "status", "watch"])
    parser.add_argument("project", type=Path)
    parser.add_argument("--repo")
    parser.add_argument("--model", action="append", default=[])
    parser.add_argument("--filename", action="append", default=[])
    args = parser.parse_args()
    root = args.project.resolve()
    if args.mode == "hook":
        try:
            observe(root)
        except Exception:
            pass  # Observation must never block a turn or echo hook input.
        print("{}")
        return
    if not root.is_dir() or root == Path("/") or root == Path.home():
        parser.error("Choose a specific existing project directory")
    if args.mode == "setup":
        setup(root)
    elif args.mode == "config":
        print(json.dumps(hook_config(root), indent=2))
    elif args.mode == "status":
        print(panel(read(folder(root) / "status.json"), int(time.time()), args.model, args.filename))
    elif args.repo:
        watch(args, root)
    else:
        parser.error("watch requires --repo OWNER/REPO")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped.")
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(str(exc)) from None
