"""Compute one release decision from a complete, local Git history."""
import re
import subprocess
from dataclasses import dataclass
from pathlib import PurePosixPath

STABLE = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
HEADER = re.compile(r"([a-z]+)(?:\([^()\n]+\))?(!)?:\s+\S")
BUMPS = ("auto", "patch", "minor", "major")
REVIEW = "module-release-review"


@dataclass(frozen=True)
class Decision:
    previous: str
    candidate: str
    reason: str
    publishable: bool = False


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8", "surrogateescape").rstrip("\n")


def runtime(path):
    p = PurePosixPath(path)
    if p.parts[0] in {"docs", "examples", "test", "tests", ".github"}:
        return False
    return p.suffix.lower() not in {".md", ".rst", ".adoc"} and path not in {
        ".gitignore", ".editorconfig", "LICENSE", "Makefile", ".terraform-docs.yml"
    }


def classify(message):
    header = HEADER.match(message)
    if (header and header[2]) or re.search(r"^BREAKING[ -]CHANGE:\s*\S", message, re.M):
        return 3
    return {"fix": 1, "perf": 1, "feat": 2}.get(header[1] if header else "", 0)


def decide(sha, bump="auto"):
    if bump not in (*BUMPS, "initial"):
        raise ValueError("Unsupported bump")
    releases = {}
    for tag in git("tag", "--list", "v*").splitlines():
        match = STABLE.fullmatch(tag)
        if match:
            releases[tuple(map(int, match.groups()))] = tag
    latest = max(releases, default=None)
    previous = releases.get(latest, "")
    if not previous:
        if bump not in ("auto", "initial"):
            raise ValueError("First release requires initial")
        return Decision("", "v0.1.0", "First release requires manual initial approval", bump == "initial")

    base = git("rev-parse", "refs/tags/" + previous + "^{commit}")
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, sha]).returncode:
        raise ValueError("Latest stable tag is outside this history")
    for tag in git("tag", "--points-at", sha).splitlines():
        if STABLE.fullmatch(tag):
            return Decision(previous, "", "Commit already tagged")
    if bump == "initial":
        raise ValueError("A release already exists")

    ranks = []
    for commit in git("rev-list", "--first-parent", base + ".." + sha).splitlines():
        parents = git("rev-list", "--parents", "-1", commit).split()[1:]
        paths = git("diff-tree", "--root", "--no-renames", "--no-commit-id",
                    "-r", "-z", "--name-only", *parents[:1], commit).split("\0")
        if any(runtime(path) for path in paths if path):
            ranks.append(classify(git("show", "-s", "--format=%B", commit)))
    if not ranks:
        return Decision(previous, "", "No runtime changes")
    if 0 in ranks and bump == "auto":
        raise ValueError("Unclassified runtime change. Review and dispatch an explicit bump")
    rank = max(ranks)
    if bump != "auto":
        if BUMPS.index(bump) < rank:
            raise ValueError("Manual bump would understate a classified change")
        rank = BUMPS.index(bump)
    version = list(latest)
    index = 3 - rank
    version[index] += 1
    version[index + 1:] = [0] * (rank - 1)
    candidate = "v%d.%d.%d" % tuple(version)
    if rank == 3 and bump == "auto":
        return Decision(previous, candidate, "Breaking change requires manual major approval")
    return Decision(previous, candidate, BUMPS[rank] + " release", True)
