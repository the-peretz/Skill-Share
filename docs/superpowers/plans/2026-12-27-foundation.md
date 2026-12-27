# Skill-Share Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Map a fixed source snapshot into a private file inventory and a public component migration guide without importing private material.

**Architecture:** Use read-only Git plumbing for tracked metadata. Keep file names and object IDs in ignored local storage. Human review controls later source transfers.

**Tech Stack:** Python 3.11+, Git, unittest and Markdown.

---

Run from the independent destination repository. Set SOURCE in the shell to the original checkout's absolute path. Use a project-only author for local commits. Never run builds in SOURCE. The remaining runtime, marketplace, clients and release milestones each get their own plan after this foundation.

### Task 1 — Inventory boundary

- [ ] Verify `git check-ignore .migration/report.json` prints the path and `git remote -v` is empty. Capture `git --no-optional-locks -C "$SOURCE" status --porcelain=v1` privately for comparison.
- [ ] Create `tests/test_inventory.py` with these tests.

```python
import unittest
from scripts.inventory import classify, inventory


class InventoryTest(unittest.TestCase):
    def test_boundary(self):
        for path in ("cli/dist/package.zip", "docs/private.md", "portal/public/logo.svg", ".env"):
            self.assertEqual(classify("100644", path), "exclude")
        self.assertEqual(classify("120000", "backend/app/link.py"), "exclude")
        self.assertEqual(classify("160000", "backend/app/module.py"), "exclude")
        self.assertEqual(classify("100644", "portal/tests/card.tsx"), "review")
        self.assertEqual(classify("100644", "cli/pyproject.toml"), "replace")

    def test_snapshot(self):
        result = inventory(".", "HEAD")
        self.assertIn(".gitignore", [f["path"] for f in result["files"]])
        self.assertTrue(all(f["blob"] for f in result["files"]))
```

- [ ] Run `python3 -B -m unittest discover -s tests -v`. Expect a missing inventory module.
- [ ] Create `scripts/inventory.py` with this implementation. Review means inspect before reuse. Replace means author a public equivalent, including configuration and build inputs. Exclude means never transfer. None of these labels authorizes copying.

```python
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path


def classify(mode, path):
    if mode not in ("100644", "100755"):
        return "exclude"
    if path.startswith("cli/") and not path.startswith("cli/dist/") and path.endswith(".py"):
        return "review"
    if path.startswith(("backend/app/", "backend/tests/", "portal/src/",
                        "portal/tests/")) and path.endswith(
                            (".py", ".ts", ".tsx", ".css")):
        return "review"
    if path.startswith(("backend/", "portal/", "cli/", "scripts/", "terraform/", ".github/")):
        if not path.startswith(("cli/dist/", "portal/public/", "portal/src/assets/")):
            return "replace"
    return "exclude"


def inventory(source, revision):
    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", source, *args], timeout=30)

    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    files = []
    for row in git("ls-tree", "-rz", commit).split(b"\0"):
        if row:
            fields, name = row.split(b"\t", 1)
            mode, _, oid = fields.decode().split()
            path = name.decode("utf-8", "surrogateescape")
            files.append(dict(path=path, blob=oid, decision=classify(mode, path)))
    return dict(revision=commit, files=files)


if __name__ == "__main__":
    result = inventory(*sys.argv[1:])
    output = Path(__file__).resolve().parents[1] / ".migration"
    if output.is_symlink():
        raise SystemExit("Refusing linked output directory")
    output.mkdir(mode=0o700, exist_ok=True)
    with (output / (result["revision"] + ".json")).open("x") as stream:
        json.dump(result, stream, indent=2)
    print(dict(Counter(item["decision"] for item in result["files"])))
```

- [ ] Repeat the test command. Expect two passing tests.
- [ ] Read `scripts/inventory.py` and `tests/test_inventory.py` in full and inspect for private data, paths, credentials and identifying literals before staging. Stop and sanitize any findings.
- [ ] Run `git add scripts/inventory.py tests/test_inventory.py && git commit -m "Inventory tracked source metadata without exporting files"`.

### Task 2 — Snapshot and review

- [ ] Set `REV=$(git --no-optional-locks -C "$SOURCE" rev-parse HEAD)`. Run `python3 -B scripts/inventory.py "$SOURCE" "$REV"` once. Expect three category totals. If the report exists, verify it against the same revision instead of overwriting it.
- [ ] Check every entry and the total against Git with this command. Expect exit zero.

```sh
python3 -B - "$SOURCE" "$REV" <<'PY'
import json, sys
from pathlib import Path
from scripts.inventory import inventory
source, rev = sys.argv[1:]
report = json.loads(Path(".migration", rev + ".json").read_text())
assert report == inventory(source, rev)
assert len({f["path"] for f in report["files"]}) == len(report["files"]) > 0
PY
git --no-optional-locks -C "$SOURCE" ls-tree -r "$REV" | wc -l
```

- [ ] Inspect tracked dependency declarations, package origins, licensing and test coverage with `git -C "$SOURCE" show "$REV:backend/requirements.txt"`, repeating for `cli/pyproject.toml` and `portal/package.json`. Use `git -C "$SOURCE" ls-tree -r --name-only "$REV"` for notices, binaries and test families. Record unresolved rights as a release blocker. Keep exact private evidence under `.migration/`.
- [ ] Create `docs/migration.md` with public aggregate counts, a component table mapping dependencies to replacements and tests, license and attribution decisions, and the next runtime slice. Include API, jobs, identity, data, scanner, storage, CLI, MCP, portal, integrations, CI and deployment. Explain disabled evaluation behavior. Do not publish source paths, identities or revisions.
- [ ] Read `docs/migration.md` in full before staging, remove private references and check all figures against the local report.
- [ ] Run `git add docs/migration.md && git diff --cached --check && git diff --cached`. Inspect all staged text for private material. Commit with `git commit -m "Map migration dependencies and verification coverage"`.

### Task 3 — Verify isolation

- [ ] Run `git ls-files -s` and verify only regular public files. Run `git status --short --ignored` and check that previews and reports remain ignored.
- [ ] Compare source status to the initial capture and confirm the source HEAD still matches REV. Investigate differences without modifying that checkout.
- [ ] Review `git log --format='%an %ae %cn %ce' -p` for sensitive content and private metadata. Check `git diff --check HEAD` and rerun the two tests. Expect no findings and no tracked changes. Keep all external publication disabled.
