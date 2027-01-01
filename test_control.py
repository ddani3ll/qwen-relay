import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import relay as v


class Controls(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.model = "example:local"
        self.tag = dict(name=self.model, digest="a"*64, details={"format": "gguf"})
        self.issue = dict(id=123, number=5, state="open", user=dict(id=1),
                          title="RELAY START", body=self.model)
        self.comments = []
        self.running = []
        self.calls = []
        self.files = {"app.py": b"pass"}
        for context in (
            patch.dict(v.os.environ, LOCALAGENT_MODELS=self.model, LOCALAGENT_PROJECT=str(root)),
            patch.multiple(v.relay, OUT=root, ROOT=root, MODEL=self.model,
                           verify=lambda: 1, github=self.gh, ollama=self.api),
            patch.object(v.review, "FILES", ("app.py",)),
            patch.object(v.review, "snapshot", lambda root: self.files),
            patch.object(v.time, "sleep"),
        ):
            context.start()
            self.addCleanup(context.stop)

    def gh(self, url, method="GET", **data):
        if method == "PATCH":
            self.issue.update(data)
        if "/comments" in url:
            if method == "GET":
                return self.comments
            self.comments.append(dict(id=len(self.comments)+1, user={"id": 1},
                                      body=data["body"], updated_at=1, created_at=1))
            return self.comments[-1]
        return self.issue.copy()

    def api(self, route, data=None):
        if route == "tags":
            return dict(models=[self.tag])
        if route == "ps":
            return dict(models=self.running)
        self.assertEqual(route, "generate")
        self.calls.append(data)
        self.running = [dict(self.tag, size_vram=1024)] if data["keep_alive"] else []
        return dict(done=True)

    def step(self):
        return v.handle(self.issue.copy(), 1)

    def approve(self):
        self.assertFalse(self.step())
        self.assertFalse(self.step())
        self.assertEqual(len(self.comments), 1)
        self.gh("/comments", "POST", body=self.comments[0]["body"].split("`")[-2])

    def test_start_restart_replay(self):
        self.assertFalse(v.ready())
        self.approve()
        self.assertTrue(self.step())
        self.assertTrue(v.ready())
        self.assertIn("VRAM", v.panel("Monitor v2"))
        self.issue["state"] = "open"
        self.step()
        self.assertEqual(self.calls, [dict(model=self.model, keep_alive="10m", stream=False)])
        self.tag["digest"] = "b"*64
        self.assertFalse(v.ready())

    def test_stop(self):
        self.approve()
        self.step()
        self.comments.clear()
        self.issue.update(state="open", id=124, number=6, title="RELAY STOP")
        self.approve()
        self.assertTrue(self.step())
        self.assertEqual(self.calls[-1]["keep_alive"], 0)
        self.assertFalse(v.ready())

    def test_foreign_and_pr(self):
        self.issue["user"]["id"] = 3
        self.step()
        self.issue.update(user={"id": 1}, pull_request={})
        self.step()
        self.assertFalse(self.comments)

    def test_reject_approval(self):
        self.approve()
        for change in ({"user":{"id":2}}, {"updated_at":2}, {"body":"APPROVE"}, {"id":0}):
            with patch.dict(self.comments[-1], change):
                self.assertFalse(self.step())
        self.comments.pop(0)
        self.assertFalse(self.step())
        self.assertFalse(self.calls)

    def test_expiry(self):
        self.approve()
        with patch.object(v.time, "time", return_value=v.time.time()+901):
            self.assertFalse(self.step())

    def test_changed(self):
        self.approve()
        self.issue["title"] = "RELAY STOP"
        self.assertFalse(self.step())
        self.issue["title"] = "RELAY START"
        self.tag["digest"] = "f"*64
        self.assertFalse(self.step())
        self.assertFalse(self.calls)

    def test_refused(self):
        for name in ("", "other:32k", self.model+"; ls", "example:cloud"):
            self.issue["body"] = name
            self.step()
        self.issue["body"] = self.model
        self.tag["remote_host"] = "example.invalid"
        self.step()
        self.assertFalse(self.comments)

    def test_isolated(self):
        self.issue.update(title="RELAY TEST", body="")
        self.approve()
        with patch.object(v.review, "run_tests", return_value="PASS") as run:
            self.assertTrue(self.step())
            run.assert_called_once_with(v.relay.ROOT, self.files, isolated=True)
        self.assertIn("PASS", self.comments[-1]["body"])

    def test_changed_files(self):
        self.issue.update(title="RELAY TEST", body=None)
        self.approve()
        self.files["app.py"] = b"changed"
        with patch.object(v.review, "run_tests") as run:
            self.assertFalse(self.step())
            run.assert_not_called()

    def test_lost_receipt(self):
        self.approve()
        with patch.object(v, "finish", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, self.step)
        self.step()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.issue["state"], "closed")

    def test_no_confirmation_by_ps(self):
        self.approve()
        with patch.object(v.relay, "ollama", side_effect=lambda r,d=None:
                          dict(done=True) if r=="generate" else self.api(r,d)):
            self.step()
        self.assertFalse(v.ready())

    def test_poll_to_panel(self):
        panels = []
        def github(url, method="GET", **data):
            if "/issues?" in url:
                return [self.issue.copy()]
            if url.endswith("/issues") and method == "POST":
                panels.append(data["body"])
                return {}
            return self.gh(url, method, **data)
        with patch.object(v.relay, "github", github):
            v.relay.cycle(v)
            self.assertIn("paused", panels[-1])
            self.gh("/comments", "POST", body=self.comments[0]["body"].split("`")[-2])
            v.relay.cycle(v)
            self.assertIn("LocalAgent Relay v4.1", panels[-1])
            self.assertIn("Loaded " + self.model, panels[-1])
            self.assertEqual(self.issue["state"], "closed")


class DefaultPolicy(unittest.TestCase):
    def test_no_models_enabled_by_default(self):
        with patch.dict(v.os.environ, {}, clear=True), patch.object(
                v.relay, "ollama", return_value={"models": [{"name": "example:local"}]}):
            self.assertEqual(v.inventory(), {})

    def test_remote_tests_disabled_without_project(self):
        with patch.dict(v.os.environ, {}, clear=True), patch.object(v.review, "FILES", ("a.py",)), patch.object(v, "version") as version:
            self.assertFalse(v.handle(dict(state="open", user={"id": 1}, title="RELAY TEST",
                                           body="", number=1), 1))
            version.assert_not_called()
