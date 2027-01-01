import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import review as r


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.enterContext(patch.object(r, "FILES", ("app/ingestion.py", "tests/test_ingestion.py")))
        self.code = self.root / r.FILES[0]
        self.code.parent.mkdir()
        self.code.write_text("x = 1\n")
        self.posts = []
        self.private = True
        ctx = patch.multiple(r.relay, REPO="example-user/queue", BASE="repos/example-user/queue", ROOT=self.root, OUT=self.root, github=self.api)
        ctx.start()
        self.addCleanup(ctx.stop)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True)

    def api(self, path, method="GET", **data):
        if path == "user":
            return {"id": 7, "login": "example-user"}
        if path == r.relay.BASE:
            return dict(full_name=r.relay.REPO, has_issues=True,
                        visibility="private" if self.private else "public")
        if method == "POST":
            self.assertEqual(path, "repos/example-user/queue/issues")
            self.posts.append(dict(data, number=8, user={"id": 7}))
            return self.posts[-1]
        return self.posts

    def test_empty_repository_and_whitelist(self):
        (self.root / "app/other.py").write_text("PRIVATE")
        (self.root / ".env").write_text("PRIVATE")
        head, old = r.baseline(self.root)
        self.assertEqual(head, "empty")
        diff = r.changes(r.snapshot(self.root), old)
        self.assertIn("+x = 1", diff)
        self.assertNotIn("PRIVATE", diff)

    def test_staged_and_unstaged(self):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "base")
        self.code.write_text("x = 2\n")
        self.git("add", ".")
        self.code.write_text("x = 3\n")
        diff = r.changes(r.snapshot(self.root), r.baseline(self.root)[1])
        self.assertIn("-x = 1", diff)
        self.assertIn("+x = 3", diff)

    def test_symlink(self):
        self.code.unlink()
        self.code.symlink_to(self.root / "private")
        with self.assertRaises(ValueError):
            r.snapshot(self.root)

    def test_blocks_secret_in_removed_lines_and_long_diff(self):
        for value in (b"ghp_synthetic", b"a" * 50000):
            with self.assertRaises(ValueError):
                r.changes({}, {r.FILES[0]: value})

    def test_summary_has_no_raw_logs(self):
        xml = self.root / "test.xml"
        xml.write_text('<testsuite><testcase/><testcase><failure>PRIVATE</failure>'
                       '</testcase><testcase><skipped/></testcase></testsuite>')
        result = r.summary(xml, 1)
        self.assertIn("passed 1 | failed 1 | errors 0 | skipped 1", result)
        self.assertNotIn("PRIVATE", result)
        self.assertIn("INCOMPLETE", r.summary(xml, 2))

    def test_private_only(self):
        self.private = False
        with self.assertRaises(SystemExit):
            r.review(send=True)
        self.assertFalse(self.posts)

    def test_change_during_tests(self):
        def change(*args):
            self.code.write_text("changed")
            return "PASS"
        with patch.object(r, "run_tests", side_effect=change), self.assertRaises(ValueError):
            r.review(send=True)
        self.assertFalse(self.posts)

    def test_no_duplicate_after_restart(self):
        with patch.object(r, "run_tests", return_value="PASS") as run:
            r.review(send=True)
            r.review(send=True)
            self.assertEqual(run.call_count, 1)
            next(self.root.glob("review-*.sent")).unlink()
            r.review(send=True)
        self.assertEqual(len(self.posts), 1)
        self.assertIn("+x = 1", self.posts[0]["body"])

    def test_local_preview(self):
        with patch.object(r, "run_tests", return_value="PASS"), patch("builtins.print"), \
             patch.object(r.relay, "github", side_effect=AssertionError):
            r.review()

    def test_synthetic_runner(self):
        python = self.root / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text("#!/bin/sh\ntest -f app/ingestion.py || exit 4\n"
                          "echo '<testsuite><testcase/></testsuite>' > result.xml\n")
        python.chmod(0o700)
        self.assertIn("PASS", r.run_tests(self.root, r.snapshot(self.root), False))
