import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

import progress as p


class Progress(unittest.TestCase):
    def setUp(self):
        self.s = {}
        self.n = 1750000000

    def send(self, kind, **data):
        self.n += 1
        e = dict(session_id="test", turn_id="t", hook_event_name=kind, **data)
        self.s = p.update(self.s, e, self.n)

    def test_approval(self):
        self.send("UserPromptSubmit", prompt="private")
        self.send("PermissionRequest")
        self.assertIn("Waiting for approval", p.panel(self.s, self.n))
        self.send("PostToolUse")
        self.assertEqual(self.s["phase"], "Working")

    def test_compactions(self):
        self.send("PreCompact")
        self.assertEqual(self.s["phase"], "Compacting")
        self.send("PostCompact")
        self.assertEqual(self.s["compactions"], 1)
        self.assertEqual(self.s["phase"], "Working")

    def test_no_idle_guess(self):
        self.send("PreModelRequest")
        self.assertIn("No recent events", p.panel(self.s, self.n+181))
        self.send("Stop")
        self.send("SessionEnd")
        self.assertEqual(self.s["phase"], "Completed turn")

    def test_failure(self):
        self.send("PostModelRequest", status="failed", error="hidden")
        self.send("Stop")
        self.assertEqual(self.s["errors"], 1)
        self.assertNotIn("hidden", json.dumps(self.s))

    def test_tools(self):
        kw = dict(tool_name="Bash", tool_input={"command":"cd project && .venv/bin/python -m pytest -q"})
        self.send("PreToolUse", **kw)
        self.assertEqual(self.s["phase"], "Testing")
        self.send("PostToolUse", tool_response="Exit code: 0\nOutput:\n70 passed in 0.5s", **kw)
        self.assertEqual(self.s["passed"], 70)
        self.send("PreToolUse", **kw)
        self.send("PostToolUse", tool_response={"exit_code":1,"output":"failure"}, **kw)
        self.assertIsNone(self.s["passed"])
        self.assertEqual(self.s["phase"], "Error")

    def test_possible_loop(self):
        for _ in range(4):
            self.send("PreToolUse", tool_name="Bash", tool_input={"command":"ls"})
        self.assertIn("Possible loop", p.panel(self.s, self.n))
        self.send("UserPromptSubmit")
        self.assertNotIn("Possible loop", p.panel(self.s, self.n))

    def test_privacy(self):
        self.send("UserPromptSubmit", prompt="sensitive", model="local:32k")
        for _ in range(2):
            self.send("PostToolUse", tool_name="apply_patch",
                      tool_input={"command":"*** Update File: private/module.py\n+sensitive"},
                      tool_response="private")
        self.assertEqual(len(self.s["files"]), 1)
        for key in ["sensitive", "module.py", "private", "local:32k"]:
            self.assertNotIn(key, json.dumps(self.s) + p.panel(self.s, self.n))
        text = p.panel(self.s, self.n, ["local:32k"], ["module.py"])
        self.assertIn("module.py", text)
        self.assertIn("local:32k", text)

    def test_ignore_other_session(self):
        self.send("PreToolUse", tool_name="Bash", tool_input={"command":"cat > code.py <<EOF"})
        self.assertEqual(self.s["phase"], "Editing")
        p.update(self.s, dict(hook_event_name="Stop",session_id="other"), self.n)
        self.assertEqual(self.s["phase"], "Editing")
        self.send("Interrupt")
        self.assertEqual(self.s["phase"], "Interrupted")

    def test_private_only(self):
        for name, visibility in [("a/b", "public"), ("a/c", "private")]:
            fake = Mock(return_value=dict(full_name=name,visibility=visibility,has_issues=True))
            with self.assertRaises(ValueError):
                p.publish("a/b", "marker", "status", fake)
            self.assertEqual(fake.call_count, 1)

    def test_publish(self):
        info = dict(full_name="a/b",visibility="private",has_issues=True)
        issue = dict(user=dict(id=1),title=p.TITLE,body="marker",number=2)
        for items, method in [([issue], "PATCH"), ([], "POST")]:
            fake = Mock(side_effect=[info, dict(id=1), items, issue])
            self.assertTrue(p.publish("a/b","marker","status",fake).endswith("/2"))
            self.assertEqual(fake.call_args.args[1],method)

    def test_preserve_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/".codex").mkdir()
            path = root/".codex/hooks.json"
            path.write_text("{}")
            with self.assertRaises(ValueError):
                p.setup(root)
            self.assertEqual(path.read_text(), "{}")

    def test_real_hook_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/"test project"
            root.mkdir()
            cfg = p.hook_config(root)
            cmd = cfg["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
            env = dict(os.environ, HOME=tmp)
            for directory in [tmp, str(root)]:
                data = dict(cwd=directory,session_id="id",hook_event_name="UserPromptSubmit",prompt="sensitive")
                out = subprocess.run(["sh","-c",cmd],env=env,input=json.dumps(data),text=True,capture_output=True,check=True)
                self.assertEqual(out.stdout.strip(),"{}")
                self.assertFalse(out.stderr)
                files = list(Path(tmp).rglob("status.json"))
                self.assertEqual(len(files), int(directory == str(root)))
            self.assertNotIn("sensitive", files[0].read_text())
            self.assertEqual(files[0].stat().st_mode & 0o777, 0o600)
