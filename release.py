"""GitHub orchestration. Never execute caller code with a write token."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from versioning import Decision, REVIEW, decide, git


def api(path, payload=None):
    command = ["gh", "api", path]
    if payload is not None:
        command += ["--method", "POST", "--input", "-"]
    return json.loads(subprocess.check_output(
        command, input=json.dumps(payload).encode() if payload is not None else None
    ))


def guard(env, repo):
    owner, name = env["GITHUB_REPOSITORY"].split("/")
    module = re.fullmatch(r"terraform-(azurerm|aws|google)-([a-z0-9][a-z0-9-]*)", name)
    if (owner.lower() != "michaelbrister" or repo["fork"] or
            not module or
            module[2] in {"template", "landing-zones"}):
        raise ValueError("Only non-fork Azure, AWS or GCP module repositories may participate")
    event = env["GITHUB_EVENT_NAME"]
    if event not in ("push", "workflow_dispatch"):
        raise ValueError("Expected a push or manual dispatch")
    if env["BUMP"] != "auto" and event != "workflow_dispatch":
        raise ValueError("Overrides require manual dispatch")
    if (env["GITHUB_REF"] != "refs/heads/" + repo["default_branch"] or
            env["PROTECTED"] != "true" or not re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"])):
        raise ValueError("Expected the tested SHA on the protected default branch")


def has_approval(reviews):
    return any(review["state"] == "approved" and
               any(e["name"] == REVIEW for e in review["environments"])
               for review in reviews)


def create_tag(path, tag, sha):
    ref = "refs/tags/" + tag
    try:
        response = api(path + "/git/refs", {"ref": ref, "sha": sha})
    except subprocess.CalledProcessError:
        # Never overwrite a tag. A simultaneous publisher may have won the race.
        obj = api(path + "/git/ref/tags/" + tag)["object"]
        if obj["type"] == "tag":
            obj = api(path + "/git/tags/" + obj["sha"])["object"]
        if obj["type"] == "commit" and obj["sha"] == sha:
            return False
        raise ValueError("Tag creation failed or the version belongs to another commit")
    if response["ref"] != ref or response["object"]["sha"] != sha:
        raise ValueError("Unexpected GitHub ref response")
    return True


def report(decision, sha, published=False):
    fields = dict(previous_tag=decision.previous, candidate_tag=decision.candidate,
                  target_sha=sha, published=str(published).lower(),
                  publishable=str(decision.publishable).lower(), summary=decision.reason)
    with open(os.environ["GITHUB_OUTPUT"], "a") as out, open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        for key, value in fields.items():
            print(f"{key}={value}", file=out)
            print(f"- {key} `{value or 'none'}`", file=summary)


def main(stage):
    if stage not in {"plan", "publish", "verify"}:
        raise ValueError("Unknown stage")
    env = os.environ
    path = "repos/" + env["GITHUB_REPOSITORY"]
    repo = api(path)
    guard(env, repo)
    sha = env["GITHUB_SHA"]
    remote = env["GITHUB_SERVER_URL"] + "/" + env["GITHUB_REPOSITORY"] + ".git"
    # Only fetch objects and refs. No checkout, hooks or module scripts in this process.
    bare = Path(env["RUNNER_TEMP"]) / "module.git"
    git("init", "--bare", "--quiet", str(bare))
    os.chdir(bare)
    git("-c", "credential.helper=!gh auth git-credential", "fetch", "--quiet", "--tags",
        remote, env["GITHUB_REF"] + ":refs/heads/tested")
    git("symbolic-ref", "HEAD", "refs/heads/tested")
    if stage == "verify":
        tag = env["EXPECTED_TAG"]
        if git("rev-parse", "refs/tags/" + tag + "^{commit}") != sha:
            raise ValueError("Published tag does not resolve to the tested commit")
        return
    if git("rev-parse", "refs/heads/tested") != sha:
        return report(Decision("", "", "Superseded by a newer push"), sha)
    decision = decide(sha, env["BUMP"])
    if stage == "plan":
        return report(decision, sha)
    if env["DRY_RUN"] != "false" or env["ENABLED"] != "true":
        raise ValueError("Publishing is disabled")
    if not decision.publishable:
        return report(decision, sha)
    if decision.candidate != env["EXPECTED_TAG"] or decision.previous != env["EXPECTED_PREVIOUS"]:
        raise ValueError("Release history changed after planning. Rerun checks")
    if env["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        reviews = api(path + "/actions/runs/" + env["GITHUB_RUN_ID"] + "/approvals")
        if not has_approval(reviews):
            raise ValueError("Missing approval for module-release-review")
    head = api(path + "/branches/" + repo["default_branch"])
    if not head["protected"] or head["commit"]["sha"] != sha:
        return report(Decision(decision.previous, "", "Branch changed before publication"), sha)
    created = create_tag(path, decision.candidate, sha)
    report(decision, sha, created)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
