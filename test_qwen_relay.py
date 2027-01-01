import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import qwen_relay as relay


class RelayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.issue = dict(id=123, number=3, user={"id": 7}, title="QWEN DRAFT",
                          body="Propose tests", state="open", updated_at="t")
        self.comments = []
        self.visibility = "private"
        self.answer = "A draft"
        self.calls = 0
        ctx = patch.multiple(relay, ROOT=Path(tmp.name), OUT=Path(tmp.name),
                             github=self.github, ollama=self.ollama)
        ctx.start()
        self.addCleanup(ctx.stop)

    def github(self, path, method="GET", **data):
        if path == "user":
            return dict(login="ddani3ll", id=7)
        if path == relay.BASE:
            return dict(full_name=relay.REPO, visibility=self.visibility, has_issues=True)
        if "/issues?" in path:
            return [self.issue.copy()]
        if path.endswith("/issues"):
            self.assertEqual(data["title"], relay.STATUS)
            return {}
        if "/comments?" in path:
            return self.comments
        if path.endswith("/comments"):
            self.assertEqual(method, "POST")
            self.comments.append(dict(user={"id": 7}, **data))
            return {}
        self.assertTrue(path.endswith("/issues/3"))
        self.issue.update(data)
        return self.issue

    def ollama(self, route, data=None):
        if route == "ps":
            return dict(models=[])
        self.calls += 1
        return dict(done=True, response=self.answer)

    def test_draft_once_and_open(self):
        relay.cycle()
        relay.cycle()
        self.assertEqual((self.calls, len(self.comments)), (1, 1))
        self.assertIn(self.answer, self.comments[0]["body"])
        self.assertEqual(self.issue["state"], "open")

    def test_public_queue_stops(self):
        self.visibility = "public"
        with self.assertRaises(SystemExit):
            relay.cycle()
        self.assertEqual(self.calls, 0)

    def test_foreign_author_and_pull_request(self):
        self.issue["user"] = {"id": 8}
        relay.cycle()
        self.issue.update(user={"id": 7}, pull_request={})
        relay.cycle()
        self.assertEqual(self.calls, 0)

    def test_changed_question(self):
        self.assertFalse(relay.draft(self.issue, 7, "stale prompt"))
        self.assertFalse(self.comments)

    def test_hold_email(self):
        self.answer = "example@example.org"
        relay.cycle()
        self.assertNotIn(self.answer, self.comments[0]["body"])

    def test_local_task(self):
        self.issue["title"] = "QWEN TASK"
        relay.cycle()
        self.assertFalse(self.comments)
        self.assertEqual((relay.OUT / "issue-3.txt").read_text(), self.answer)
        self.assertEqual(self.issue["state"], "closed")

    def test_check(self):
        self.issue["title"] = "QWEN CHECK"
        self.answer = "OK"
        relay.cycle()
        self.assertEqual(self.issue["state"], "closed")
