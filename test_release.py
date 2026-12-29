import os
import unittest
from unittest.mock import patch

import release


class PublishTest(unittest.TestCase):
    def setUp(self):
        sha = self.sha = "a" * 40
        self.env = dict(GITHUB_REPOSITORY="michaelbrister/tf-module-azurerm-resource-group",
                        GITHUB_SERVER_URL="https://github.com", GITHUB_EVENT_NAME="push",
                        GITHUB_REF="refs/heads/main", GITHUB_SHA=sha, GITHUB_RUN_ID="1",
                        PROTECTED="true", RUNNER_TEMP="/tmp", BUMP="auto", ENABLED="true",
                        DRY_RUN="false", EXPECTED_PREVIOUS="v1.0.0", EXPECTED_TAG="v1.0.1")
        self.repo = dict(default_branch="main", fork=False)
        self.head = dict(protected=True, commit=dict(sha=sha))
        for key in ("git", "os.chdir", "decide", "api", "report", "create_tag"):
            mock = patch("release." + key)
            setattr(self, key.split(".")[-1], mock.start())
            self.addCleanup(mock.stop)
        self.git.return_value = sha
        self.decide.return_value = release.Decision("v1.0.0", "v1.0.1", "patch", True)
        self.api.side_effect = [self.repo, self.head]

    def publish(self, **changes):
        with patch.dict(os.environ, {**self.env, **changes}):
            release.main("publish")

    def test_disabled(self):
        for changes in [dict(DRY_RUN="true"), dict(ENABLED="false")]:
            self.api.side_effect = [self.repo]
            with self.assertRaisesRegex(ValueError, "disabled"):
                self.publish(**changes)
        self.create_tag.assert_not_called()

    def test_branch_advanced(self):
        self.head["commit"]["sha"] = "b" * 40
        self.publish()
        self.create_tag.assert_not_called()

    def test_history_changed(self):
        with self.assertRaisesRegex(ValueError, "history changed"):
            self.publish(EXPECTED_TAG="v1.0.2")
        self.create_tag.assert_not_called()

    def test_missing_review(self):
        self.api.side_effect = [self.repo, []]
        with self.assertRaisesRegex(ValueError, "Missing approval"):
            self.publish(GITHUB_EVENT_NAME="workflow_dispatch", BUMP="patch")
        self.create_tag.assert_not_called()

    def test_publish(self):
        self.publish()
        self.create_tag.assert_called_once_with("repos/" + self.env["GITHUB_REPOSITORY"],
                                                "v1.0.1", self.sha)
