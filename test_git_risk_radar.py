#!/usr/bin/env python3
"""Tests for git-risk-radar."""

import os
import sys
import ast
import json
import shutil
import tempfile
import unittest
import subprocess
from pathlib import Path

# Make sure the module is importable
sys.path.insert(0, os.path.dirname(__file__))
import git_risk_radar as grr


class TestBugKeywordRegex(unittest.TestCase):
    def test_matches_fix(self):
        self.assertIsNotNone(grr.BUG_KEYWORDS.search("fix: null pointer"))

    def test_matches_bug(self):
        self.assertIsNotNone(grr.BUG_KEYWORDS.search("bug in authentication"))

    def test_matches_hotfix(self):
        self.assertIsNotNone(grr.BUG_KEYWORDS.search("hotfix release"))

    def test_no_match_feature(self):
        self.assertIsNone(grr.BUG_KEYWORDS.search("feat: add new feature"))

    def test_case_insensitive(self):
        self.assertIsNotNone(grr.BUG_KEYWORDS.search("FIX login issue"))


class TestPythonComplexity(unittest.TestCase):
    def _write_tmp(self, src: str) -> str:
        tf = tempfile.NamedTemporaryFile(suffix=".py", delete=False, mode="w")
        tf.write(src)
        tf.close()
        return tf.name

    def tearDown(self):
        pass  # files cleaned per test

    def test_simple_function(self):
        path = self._write_tmp("def foo():\n    return 1\n")
        score = grr.compute_python_complexity(path)
        os.unlink(path)
        self.assertGreaterEqual(score, 1.0)

    def test_complex_function(self):
        src = """
def bar(x, y):
    if x > 0:
        for i in range(y):
            if i % 2 == 0:
                pass
    return x
"""
        path = self._write_tmp(src)
        score = grr.compute_python_complexity(path)
        os.unlink(path)
        self.assertGreater(score, 2.0)

    def test_invalid_syntax_returns_zero(self):
        path = self._write_tmp("def foo(: pass")
        score = grr.compute_python_complexity(path)
        os.unlink(path)
        self.assertEqual(score, 0.0)

    def test_empty_file(self):
        path = self._write_tmp("")
        score = grr.compute_python_complexity(path)
        os.unlink(path)
        self.assertEqual(score, 0.0)


class TestFileRiskDataclass(unittest.TestCase):
    def test_default_values(self):
        fr = grr.FileRisk(path="foo.py")
        self.assertEqual(fr.commit_count, 0)
        self.assertEqual(fr.bug_commit_count, 0)
        self.assertEqual(fr.risk_level, "low")
        self.assertEqual(fr.risk_score, 0.0)

    def test_asdict(self):
        from dataclasses import asdict
        fr = grr.FileRisk(path="bar.py", commit_count=5, risk_level="high")
        d = asdict(fr)
        self.assertEqual(d["path"], "bar.py")
        self.assertEqual(d["commit_count"], 5)


class TestGitIntegration(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp()
        env = os.environ.copy()
        env["GIT_AUTHOR_NAME"] = "Test"
        env["GIT_AUTHOR_EMAIL"] = "test@test.com"
        env["GIT_COMMITTER_NAME"] = "Test"
        env["GIT_COMMITTER_EMAIL"] = "test@test.com"
        self.env = env

        subprocess.run(["git", "init", "-b", "main"], cwd=self.repo,
                       capture_output=True, check=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"],
                       cwd=self.repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"],
                       cwd=self.repo, capture_output=True)

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def _commit(self, filename: str, content: str, message: str):
        p = Path(self.repo) / filename
        p.write_text(content)
        subprocess.run(["git", "add", filename], cwd=self.repo,
                       capture_output=True, env=self.env)
        subprocess.run(["git", "commit", "-m", message], cwd=self.repo,
                       capture_output=True, env=self.env)

    def test_is_git_repo(self):
        self.assertTrue(grr.is_git_repo(self.repo))

    def test_not_git_repo(self):
        tmpdir = tempfile.mkdtemp()
        self.assertFalse(grr.is_git_repo(tmpdir))
        shutil.rmtree(tmpdir)

    def test_get_tracked_files_empty(self):
        files = grr.get_tracked_python_files(self.repo)
        self.assertEqual(files, [])

    def test_analyze_repo_basic(self):
        self._commit("app.py", "def foo(): pass\n", "feat: add app")
        self._commit("app.py", "def foo(): return 1\n", "fix: correct return")
        results = grr.analyze_repo(self.repo, top_n=10, min_commits=1)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].path, "app.py")
        self.assertGreater(results[0].commit_count, 0)
        self.assertGreater(results[0].risk_score, 0)

    def test_bug_commit_counted(self):
        self._commit("svc.py", "def run(): pass\n", "feat: add service")
        self._commit("svc.py", "def run(): return 0\n", "fix null pointer crash")
        results = grr.analyze_repo(self.repo, top_n=10)
        self.assertEqual(results[0].bug_commit_count, 1)

    def test_risk_levels_assigned(self):
        # Single file: max score on all axes → should be normalized to some level
        for i in range(5):
            self._commit("core.py", f"x = {i}\n", f"fix regression {i}")
        results = grr.analyze_repo(self.repo)
        self.assertIn(results[0].risk_level, ["low", "medium", "high", "critical"])


class TestLevelColor(unittest.TestCase):
    def test_critical_contains_red(self):
        color = grr.level_color("critical")
        self.assertIn("\033[", color)

    def test_unknown_returns_reset(self):
        color = grr.level_color("unknown")
        self.assertEqual(color, grr.RESET)


if __name__ == "__main__":
    unittest.main()
