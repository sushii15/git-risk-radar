#!/usr/bin/env python3
"""
git-risk-radar: Analyze a git repository to score files by bug risk.

Uses git history + AST complexity analysis to identify high-risk files
without any external API keys or ML frameworks.
"""

import os
import re
import ast
import sys
import json
import argparse
import subprocess
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from typing import Optional


# ── ANSI colors (terminal output) ──────────────────────────────────────────
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"

BUG_KEYWORDS = re.compile(
    r"\b(fix|bug|error|crash|issue|hotfix|patch|revert|broken|fail|defect|regression|workaround)\b",
    re.IGNORECASE,
)


@dataclass
class FileRisk:
    path: str
    commit_count: int = 0
    bug_commit_count: int = 0
    unique_authors: int = 0
    lines_changed: int = 0
    complexity_score: float = 0.0
    recency_days: float = 0.0
    risk_score: float = 0.0
    risk_level: str = "low"


def run_git(cmd: list[str], cwd: str) -> str:
    """Run a git command and return stdout."""
    result = subprocess.run(
        ["git"] + cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def is_git_repo(path: str) -> bool:
    return run_git(["rev-parse", "--git-dir"], path) != ""


def get_file_log(repo: str, filepath: str) -> list[dict]:
    """Return list of commits touching this file."""
    log_fmt = "%H\x1f%ae\x1f%s\x1f%ct"
    raw = run_git(
        ["log", "--follow", f"--format={log_fmt}", "--numstat", "--", filepath],
        repo,
    )
    commits = []
    current: dict = {}
    for line in raw.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4:
            if current:
                commits.append(current)
            current = {
                "hash": parts[0],
                "author": parts[1],
                "subject": parts[2],
                "timestamp": int(parts[3]) if parts[3].isdigit() else 0,
                "added": 0,
                "deleted": 0,
            }
        elif line and current:
            cols = line.split("\t")
            if len(cols) == 3:
                try:
                    current["added"] += int(cols[0]) if cols[0] != "-" else 0
                    current["deleted"] += int(cols[1]) if cols[1] != "-" else 0
                except ValueError:
                    pass
    if current:
        commits.append(current)
    return commits


def compute_python_complexity(filepath: str) -> float:
    """
    Approximate McCabe complexity via AST:
    count branches (if/elif/else/for/while/try/except/with) per function.
    Returns average complexity across all functions.
    """
    try:
        source = Path(filepath).read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
    except (SyntaxError, OSError):
        return 0.0

    complexities = []

    class ComplexityVisitor(ast.NodeVisitor):
        def __init__(self):
            self.complexity = 1  # base

        def visit_If(self, node):
            self.complexity += 1
            self.generic_visit(node)

        def visit_For(self, node):
            self.complexity += 1
            self.generic_visit(node)

        def visit_While(self, node):
            self.complexity += 1
            self.generic_visit(node)

        def visit_ExceptHandler(self, node):
            self.complexity += 1
            self.generic_visit(node)

        def visit_With(self, node):
            self.complexity += 1
            self.generic_visit(node)

        def visit_BoolOp(self, node):
            self.complexity += len(node.values) - 1
            self.generic_visit(node)

        def visit_Assert(self, node):
            self.complexity += 1
            self.generic_visit(node)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            v = ComplexityVisitor()
            v.visit(node)
            complexities.append(v.complexity)

    return sum(complexities) / len(complexities) if complexities else 0.0


def get_tracked_python_files(repo: str) -> list[str]:
    """Return list of tracked .py files in the repo."""
    raw = run_git(["ls-files", "*.py"], repo)
    if not raw:
        raw = run_git(["ls-files", "--", "**/*.py"], repo)
    return [f for f in raw.splitlines() if f.endswith(".py")]


def analyze_repo(repo: str, top_n: int = 20, min_commits: int = 1) -> list[FileRisk]:
    """Analyze all Python files in a repo and return risk-sorted results."""
    import time

    now = time.time()
    files = get_tracked_python_files(repo)

    if not files:
        print(f"{YELLOW}No tracked Python files found.{RESET}")
        return []

    results: list[FileRisk] = []

    for fpath in files:
        abs_path = os.path.join(repo, fpath)
        commits = get_file_log(repo, fpath)

        if len(commits) < min_commits:
            continue

        fr = FileRisk(path=fpath)
        fr.commit_count = len(commits)
        fr.bug_commit_count = sum(
            1 for c in commits if BUG_KEYWORDS.search(c.get("subject", ""))
        )
        fr.unique_authors = len({c["author"] for c in commits if c.get("author")})
        fr.lines_changed = sum(
            c.get("added", 0) + c.get("deleted", 0) for c in commits
        )

        latest_ts = max((c.get("timestamp", 0) for c in commits), default=0)
        fr.recency_days = (now - latest_ts) / 86400 if latest_ts else 9999

        if os.path.isfile(abs_path):
            fr.complexity_score = compute_python_complexity(abs_path)

        results.append(fr)

    # ── Score normalization ──────────────────────────────────────────────────
    if not results:
        return []

    max_commits = max(r.commit_count for r in results) or 1
    max_bug = max(r.bug_commit_count for r in results) or 1
    max_lines = max(r.lines_changed for r in results) or 1
    max_complexity = max(r.complexity_score for r in results) or 1
    max_authors = max(r.unique_authors for r in results) or 1

    for r in results:
        # Weights: bug commits 40%, change frequency 25%, complexity 20%, churn 10%, authors 5%
        r.risk_score = (
            0.40 * (r.bug_commit_count / max_bug)
            + 0.25 * (r.commit_count / max_commits)
            + 0.20 * (r.complexity_score / max_complexity)
            + 0.10 * (r.lines_changed / max_lines)
            + 0.05 * (r.unique_authors / max_authors)
        )
        # Recency bonus: files changed recently get a small bump
        if r.recency_days < 7:
            r.risk_score = min(1.0, r.risk_score * 1.15)

        if r.risk_score >= 0.7:
            r.risk_level = "critical"
        elif r.risk_score >= 0.45:
            r.risk_level = "high"
        elif r.risk_score >= 0.25:
            r.risk_level = "medium"
        else:
            r.risk_level = "low"

    results.sort(key=lambda x: x.risk_score, reverse=True)
    return results[:top_n]


def level_color(level: str) -> str:
    return {
        "critical": RED + BOLD,
        "high": RED,
        "medium": YELLOW,
        "low": GREEN,
    }.get(level, RESET)


def print_table(results: list[FileRisk]) -> None:
    if not results:
        print("No results.")
        return

    header = (
        f"{'RISK':^8}  {'SCORE':^6}  {'COMMITS':^7}  "
        f"{'BUG-FIX':^7}  {'COMPLEX':^7}  FILE"
    )
    print(f"\n{BOLD}{CYAN}{header}{RESET}")
    print("─" * 80)
    for r in results:
        col = level_color(r.risk_level)
        print(
            f"{col}{r.risk_level.upper():^8}{RESET}  "
            f"{r.risk_score:6.3f}  "
            f"{r.commit_count:^7d}  "
            f"{r.bug_commit_count:^7d}  "
            f"{r.complexity_score:^7.1f}  "
            f"{r.path}"
        )
    print()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="git-risk-radar: Score Python files by bug risk using git history + AST analysis."
    )
    parser.add_argument(
        "repo",
        nargs="?",
        default=".",
        help="Path to git repository (default: current directory)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Number of top-risk files to show (default: 20)",
    )
    parser.add_argument(
        "--min-commits",
        type=int,
        default=1,
        help="Minimum commits before a file is scored (default: 1)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON",
    )
    parser.add_argument(
        "--threshold",
        choices=["low", "medium", "high", "critical"],
        default=None,
        help="Only show files at or above this risk level",
    )
    args = parser.parse_args()

    repo = os.path.abspath(args.repo)

    if not is_git_repo(repo):
        print(f"{RED}Error:{RESET} '{repo}' is not a git repository.")
        return 1

    print(f"{BOLD}git-risk-radar{RESET} — analyzing {CYAN}{repo}{RESET}")
    results = analyze_repo(repo, top_n=args.top, min_commits=args.min_commits)

    if args.threshold:
        order = ["low", "medium", "high", "critical"]
        cutoff = order.index(args.threshold)
        results = [r for r in results if order.index(r.risk_level) >= cutoff]

    if args.json:
        print(json.dumps([asdict(r) for r in results], indent=2))
    else:
        print_table(results)
        if results:
            critical = sum(1 for r in results if r.risk_level == "critical")
            high = sum(1 for r in results if r.risk_level == "high")
            print(f"Summary: {RED}{BOLD}{critical} critical{RESET}, {RED}{high} high{RESET} risk files detected.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
