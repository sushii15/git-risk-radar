# git-risk-radar 🎯

![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://img.shields.io/badge/tests-passing-brightgreen)
![No API keys](https://img.shields.io/badge/API%20keys-none%20required-success)

**Score Python files by bug risk using git history + AST complexity analysis — no ML frameworks, no API keys.**

git-risk-radar analyzes your repository's git log and source code structure to surface the files most likely to contain bugs, using a weighted scoring model across five dimensions:

- **Bug-fix commit density** (40%) — how often commits to this file mention fix/bug/crash/regression
- **Change frequency** (25%) — files touched by many commits accumulate more risk
- **Cyclomatic complexity** (20%) — branches, loops, and exception handlers measured via Python's built-in `ast`
- **Code churn** (10%) — lines added + deleted across all commits
- **Author breadth** (5%) — files touched by many different authors tend to have more surprises

---

## Why This Is Useful

When reviewing a PR or preparing for a refactor, knowing *which files have historically been the most bug-prone* helps you focus your attention. git-risk-radar gives you that signal in seconds, from nothing but your git history.

---

## Installation

```bash
git clone https://github.com/sushii15/git-risk-radar.git
cd git-risk-radar
# No external dependencies needed — uses Python stdlib only
python3 git_risk_radar.py --help
```

Requirements: Python 3.10+, git

---

## Usage

```bash
# Analyze current directory
python3 git_risk_radar.py

# Analyze a specific repo, show top 30 files
python3 git_risk_radar.py /path/to/your/repo --top 30

# Only show high and critical risk files
python3 git_risk_radar.py . --threshold high

# Output as JSON (for CI/CD integration)
python3 git_risk_radar.py . --json

# Only score files with at least 3 commits
python3 git_risk_radar.py . --min-commits 3
```

### Example Output

```
git-risk-radar — analyzing /home/user/myproject

  RISK    SCORE   COMMITS  BUG-FIX  COMPLEX  FILE
────────────────────────────────────────────────────────────────────────────────
CRITICAL  0.847      87       23      14.2   core/auth/session.py
HIGH      0.631      54       11       9.8   api/endpoints/payments.py
HIGH      0.589      41        8      12.1   workers/email_sender.py
MEDIUM    0.412      29        4       6.3   utils/validators.py
MEDIUM    0.388      33        3       4.1   models/user.py
LOW       0.198      12        1       2.5   helpers/config.py

Summary: 1 critical, 2 high risk files detected.
```

---

## How the Score Is Computed

Each file receives a normalized score between 0 and 1:

```
risk_score =
  0.40 × (bug_commits / max_bug_commits)
+ 0.25 × (commit_count / max_commit_count)
+ 0.20 × (complexity / max_complexity)
+ 0.10 × (lines_changed / max_lines_changed)
+ 0.05 × (unique_authors / max_authors)
```

Files modified in the last 7 days receive a 15% recency boost.

| Score Range | Risk Level |
|------------|-----------|
| 0.70 – 1.00 | 🔴 Critical |
| 0.45 – 0.69 | 🟠 High |
| 0.25 – 0.44 | 🟡 Medium |
| 0.00 – 0.24 | 🟢 Low |

---

## Running Tests

```bash
python3 test_git_risk_radar.py -v
# Expected: 19 tests, all OK
```

---

## CI/CD Integration

Pipe JSON output into any quality gate:

```bash
python3 git_risk_radar.py . --json | python3 -c "
import json, sys
results = json.load(sys.stdin)
critical = [r for r in results if r['risk_level'] == 'critical']
if critical:
    print(f'FAIL: {len(critical)} critical-risk file(s) detected')
    sys.exit(1)
"
```

---

## Contributing

1. Fork the repo
2. Create a feature branch: `git checkout -b feat/my-improvement`
3. Add tests for new behavior
4. Run the test suite: `python3 test_git_risk_radar.py -v`
5. Open a pull request

All contributions welcome — scoring weights, new signals (test coverage proximity, dependency depth, etc.), output formats, and more.

---

## License

MIT License — Copyright (c) 2026 sushii15

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
