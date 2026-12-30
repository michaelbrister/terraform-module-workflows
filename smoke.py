"""Validate a consumer using the exact module Git ref. No GitHub write access."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def smoke(bare, ref, sha):
    actual = subprocess.check_output(["git", "--git-dir", str(bare), "rev-parse",
                                      ref + "^{commit}"], text=True).strip()
    if actual != sha:
        raise ValueError("Unexpected smoke test target")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        checkout = root / "module"
        subprocess.run(["git", "clone", "-q", "--no-checkout", str(bare), str(checkout)], check=True)
        subprocess.run(["git", "-C", str(checkout), "checkout", "-q", "--detach", sha], check=True)
        # Git sources install into a separate module tree. No sibling checkouts exist.
        fixture = checkout / "examples/basic"
        consumer = root / "consumer"
        consumer.mkdir()
        if fixture.is_dir():
            for file in fixture.glob("*.tf"):
                shutil.copyfile(file, consumer / file.name)
            main = consumer / "main.tf"
            body = main.read_text()
        else:
            repo = os.environ.get("GITHUB_REPOSITORY", "").split("/")[-1]
            if not repo.startswith("terraform-azurerm-"):
                raise ValueError("AWS and GCP modules require examples/basic/main.tf")
            # Older leaf modules keep the sample inputs in a native mocked test.
            test = (checkout / "tests/plan.tftest.hcl").read_text()
            inputs = re.search(r"^variables\s*\{(.*?)^\}", test, re.M | re.S)
            if not inputs:
                raise ValueError("Supply a standalone examples/basic fixture")
            main = consumer / "main.tf"
            body = 'provider "azurerm" {\n  features {}\n}\nmodule "example" {\n source = "../.."\n' + inputs[1] + '}\n'
        source = f"git::{bare.as_uri()}?ref={ref}"
        body, count = re.subn(r'(?m)^(\s*source\s*=\s*)"\.\./\.\."', rf'\g<1>"{source}"', body)
        if count != 1:
            raise ValueError("Expected a single local module in examples/basic")
        main.write_text(body)
        for args in [["init", "-backend=false", "-input=false"], ["validate"]]:
            subprocess.run(["terraform", *args, "-no-color"], cwd=consumer, check=True)


if __name__ == "__main__":
    smoke(Path(os.environ["RUNNER_TEMP"]) / "module.git", sys.argv[1], os.environ["GITHUB_SHA"])
