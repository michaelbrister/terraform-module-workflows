import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from smoke import smoke


class ConsumerTest(unittest.TestCase):
    def check_consumer(self, module=None):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "fixture"
            example = repo / "examples/basic"
            example.mkdir(parents=True)
            if module:
                for path in ("", "examples/basic"):
                    for file in (module / path).glob("*.tf"):
                        shutil.copyfile(file, repo / path / file.name)
            else:
                (repo / "main.tf").write_text('variable "name" { type = string }\n')
                (example / "main.tf").write_text('module "demo" {\n source = "../.."\n name = "sample"\n}\n')

            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=Test",
                                                "-c", "user.email=test@example.org",
                                                "-c", "commit.gpgsign=false", *args], text=True).strip()

            git("init", "-q", "-b", "main")
            git("add", ".")
            git("commit", "-qm", "feat: initial")
            sha = git("rev-parse", "HEAD")
            bare = Path(tmp) / "module.git"
            git("clone", "-q", "--bare", ".", str(bare))
            smoke(bare, sha, sha)
            git("--git-dir", str(bare), "tag", "--no-sign", "v0.1.0", sha)
            smoke(bare, "v0.1.0", sha)
            with self.assertRaises(ValueError):
                smoke(bare, "v0.1.0", "0" * 40)

    def test_consumer(self):
        self.check_consumer()


if __name__ == "__main__":
    for name in ("resource-group", "virtual-network"):
        ConsumerTest().check_consumer(Path("../terraform-azurerm-" + name))
