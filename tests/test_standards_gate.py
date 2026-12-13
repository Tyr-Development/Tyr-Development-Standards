"""Run the actual required-gate shell against local Git candidate fixtures."""
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest

SOURCE = Path(__file__).resolve().parents[1] / ".github/workflows/standards-gate.yml"
STEP = SOURCE.read_text().split("      - name: Verify exact checkout and identify Library changes\n", 1)[1]
SHELL = textwrap.dedent(STEP.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0])


class StandardsGateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.base = self.commit("README.md", "base")
        self.git("checkout", "-qb", "first")
        self.first = self.commit("libraries/tyr-library/fixture.txt", "library")
        self.git("checkout", "-q", "main")
        self.git("merge", "--no-ff", "-qm", "first merge", "first")
        self.intermediate = self.git("rev-parse", "HEAD")
        self.git("checkout", "-qb", "second", self.base)
        self.second = self.commit("README.md", "docs")
        self.git("checkout", "-q", "main")
        self.git("merge", "--no-ff", "-qm", "second merge", "second")
        self.group = self.git("rev-parse", "HEAD")
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        self.ref = "refs/heads/gh-readonly-queue/main/pr-2-fixture"

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        self.git("add", ".")
        self.git("commit", "-qm", contents)
        return self.git("rev-parse", "HEAD")

    def run_gate(self, **overrides):
        output = self.root / "output"
        output.write_text("")
        env = dict(os.environ, EVENT="merge_group", GITHUB_SHA=self.group,
                   GITHUB_REF=self.ref, GROUP_BASE=self.base, GROUP_HEAD=self.group,
                   GROUP_BASE_REF="refs/heads/main", GROUP_HEAD_REF=self.ref,
                   BASE="", HEAD="", GITHUB_OUTPUT=str(output))
        env.update(overrides)
        result = subprocess.run(["bash", "-c", SHELL], cwd=self.root, env=env,
                                text=True, capture_output=True)
        return result, output.read_text()

    def assert_pass(self, library, **overrides):
        result, output = self.run_gate(**overrides)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("library=" + library + "\n", output)
        return result.stdout

    def assert_fail(self, **overrides):
        result, output = self.run_gate(**overrides)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output, "")

    def test_cumulative_group_includes_earlier_library_change(self):
        log = self.assert_pass("true")
        self.assertIn(f"candidate={self.group} base={self.base} head={self.group} tree={self.tree}", log)

    def test_docs_only_group_delta(self):
        self.assert_pass("false", GROUP_BASE=self.intermediate)

    def test_wrong_group_identity(self):
        for overrides in ({"GROUP_HEAD": self.second}, {"GROUP_HEAD": ""},
                          {"GROUP_BASE_REF": "refs/heads/other"},
                          {"GROUP_HEAD_REF": ""}, {"GROUP_HEAD_REF": "refs/heads/other"}):
            with self.subTest(overrides=overrides):
                self.assert_fail(**overrides)

    def test_bad_base(self):
        for base in ("", "invalid", self.group, "0" * 40):
            with self.subTest(base=base):
                self.assert_fail(GROUP_BASE=base)
        self.git("checkout", "-qb", "diverged", self.base)
        unrelated = self.commit("other.txt", "unrelated")
        self.git("checkout", "-q", "main")
        self.assert_fail(GROUP_BASE=unrelated)

    def test_wrong_checkout(self):
        self.git("checkout", "-q", self.intermediate)
        self.assert_fail()

    def test_existing_pr_parents_and_push_ancestry(self):
        self.assert_pass("false", EVENT="pull_request", BASE=self.intermediate, HEAD=self.second)
        self.assert_fail(EVENT="pull_request", BASE=self.base, HEAD=self.second)
        self.assert_pass("true", EVENT="push", BASE=self.base)
        self.assert_fail(EVENT="unsupported", BASE=self.base)
