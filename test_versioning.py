import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release
from versioning import decide, git


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        git("init", "-q", "-b", "main")
        git("config", "user.name", "Local tests")
        git("config", "user.email", "test@example.invalid")
        git("config", "commit.gpgsign", "false")
        git("config", "tag.gpgsign", "false")
        self.initial = self.commit("Initial module")

    def commit(self, message, path="main.tf"):
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as file:
            file.write("# change\n")
        git("add", path)
        git("commit", "-qm", message)
        return git("rev-parse", "HEAD")

    def test_initial_requires_review(self):
        self.assertFalse(decide(self.initial).publishable)
        self.assertEqual(decide(self.initial, "initial").candidate, "v0.1.0")
        git("tag", "-a", "v0.1.0", "-m", "Initial")
        self.assertFalse(decide(self.initial).candidate)

    def test_mixed_numeric_history(self):
        for tag in ("v1.9.0", "v1.10.0", "v09.9.9", "v2.0.0-rc.1", "release"):
            git("tag", tag)
        self.commit("feat(network): add a subnet", "modules/network/main.tf")
        self.commit("perf: tune", "scripts/start.sh")
        result = decide(self.commit("docs: describe it", "README.md"))
        self.assertEqual(result.candidate, "v1.11.0")
        self.assertTrue(result.publishable)

    def test_patch_and_manual(self):
        git("tag", "v1.0.0")
        self.assertEqual(decide(self.commit("fix: render", "files/script.tftpl")).candidate, "v1.0.1")
        head = self.commit("change defaults")
        with self.assertRaises(ValueError):
            decide(head)
        self.assertEqual(decide(head, "minor").candidate, "v1.1.0")

    def test_breaking(self):
        git("tag", "v0.8.4")
        for msg in ("feat!: required field", "fix: rename\n\nBREAKING CHANGE: input removed"):
            head = self.commit(msg)
            self.assertFalse(decide(head).publishable)
            self.assertEqual(decide(head, "major").candidate, "v1.0.0")
            with self.assertRaises(ValueError):
                decide(head, "minor")

    def test_docs_skip(self):
        git("tag", "v1.2.3")
        for path in ["README.md", "examples/basic/main.tf", ".github/workflows/ci.yml", "test/module_test.go"]:
            self.assertFalse(decide(self.commit("feat: example", path)).candidate)

    def test_unreachable(self):
        git("switch", "-qc", "other")
        self.commit("fix: branch")
        git("tag", "v9.0.0")
        git("switch", "-q", "main")
        with self.assertRaises(ValueError):
            decide(self.initial)

    def test_first_parent(self):
        git("tag", "v1.0.0")
        git("switch", "-qc", "feature")
        self.commit("work in progress")
        git("switch", "-q", "main")
        git("merge", "--no-ff", "-qm", "feat: merged", "feature")
        self.assertEqual(decide(git("rev-parse", "HEAD")).candidate, "v1.1.0")


class Publication(unittest.TestCase):
    def test_guard(self):
        repo = dict(fork=False, default_branch="main")
        env = dict(GITHUB_REPOSITORY="michaelbrister/terraform-azurerm-resource-group",
                   GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main", PROTECTED="true",
                   GITHUB_SHA="a"*40, BUMP="auto")
        for provider in ("azurerm", "aws", "google"):
            release.guard(dict(env, GITHUB_REPOSITORY=f"michaelbrister/terraform-{provider}-network"), repo)
        for invalid in ("aws-template", "google-landing-zones", "gcp-network", "other-network", "aws-"):
            with self.assertRaises(ValueError):
                release.guard(dict(env, GITHUB_REPOSITORY="michaelbrister/terraform-"+invalid), repo)
        for bad in [dict(GITHUB_EVENT_NAME="pull_request"), dict(PROTECTED="false"),
                    dict(GITHUB_REF="refs/tags/v1.0.0"), dict(GITHUB_REF="refs/heads/topic"),
                    dict(BUMP="major"), dict(GITHUB_REPOSITORY="michaelbrister/terraform-azurerm-template"),
                    dict(GITHUB_REPOSITORY="external/terraform-azurerm-test")]:
            with self.assertRaises(ValueError):
                release.guard({**env, **bad}, repo)
        with self.assertRaises(ValueError):
            release.guard(env, dict(repo, fork=True))

    def test_approval(self):
        review = dict(state="approved", environments=[dict(name="module-release-review")])
        self.assertTrue(release.has_approval([review]))
        self.assertFalse(release.has_approval([]))
        self.assertFalse(release.has_approval([dict(review, state="rejected")]))

    @patch("release.api")
    def test_create_only(self, api):
        sha = "b"*40
        api.return_value = {"ref": "refs/tags/v1.2.3", "object": {"sha": sha}}
        self.assertTrue(release.create_tag("repos/org/module", "v1.2.3", sha))
        api.assert_called_once_with("repos/org/module/git/refs", {"ref": "refs/tags/v1.2.3", "sha": sha})

    @patch("release.api")
    def test_racing_publishers(self, api):
        sha = "a"*40
        for target in (sha, "b"*40):
            api.side_effect = [subprocess.CalledProcessError(1, "gh"),
                               {"object": {"type": "commit", "sha": target}}]
            if target == sha:
                self.assertFalse(release.create_tag("repo", "v1.0.1", sha))
            else:
                with self.assertRaises(ValueError):
                    release.create_tag("repo", "v1.0.1", sha)


if __name__ == "__main__":
    unittest.main()
