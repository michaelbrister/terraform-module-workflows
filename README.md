# Terraform module versioning

Shared GitHub Actions workflow for independent Azure, AWS and Google Cloud module repositories. Dry runs are the default. No deployment, cloud credentials or Terraform apply is involved.

## Pilot a module

1. Review and publish this directory as the root of the public GitHub.com repository `michaelbrister/terraform-module-workflows`. Record the reviewed 40-character commit SHA. The [reusable workflow](.github/workflows/tag-module.yml) checks its [job identity](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#job-context) before loading its Python files. Changing the owner or repository requires updating the identity checks and caller allowlist.
2. Start with resource-group and virtual-network. Inspect their existing release tags and protect their default branches. Merge the triggers and version job from [examples/module-ci.yml](examples/module-ci.yml) into each existing CI workflow. Keep the repository's own check steps and replace the zero SHA. Require checks and review changes to workflow files.
3. Leave `dry_run: true` and the repository variable unset. GitHub checks the caller permission ceiling even when the publishing job is skipped. Allow `contents: write` on the version call only. The pinned workflow limits plan and verify to read access. Push to the protected default branch or manually run Terraform there. Inspect the job summary and outputs `previous_tag`, `candidate_tag`, `target_sha`, `published` and `summary`. Pull requests run checks only. Failed checks skip versioning.
4. Before live use, protect release tags from updates and deletions while allowing creation by the workflow. Create two caller environments limited to the default branch. Configure required reviewers and prevent self-review on `module-release-review`. Use `module-release-auto` for routine automatic releases. Manual publication also checks the [run approval history](https://docs.github.com/en/rest/actions/workflow-runs#get-the-review-history-for-a-workflow-run).
5. In a reviewed change, set `dry_run: false`. Set the caller repository variable `MODULE_AUTOTAG_ENABLED` to `true` when ready. For an unversioned module, dispatch with `initial` and approve the environment. Confirm the verification job succeeds before expanding rollout. Clear the variable to disable new publications and restore dry-run mode.

## Version decisions

Use conventional squash titles. The highest runtime change across first-parent commits since the highest reachable stable version wins. An unreachable highest stable tag blocks release. Prereleases are ignored.

| Change | Decision |
| --- | --- |
| No stable version | Preview v0.1.0, require manual initial |
| fix or perf | Patch |
| feat | Minor |
| Breaking marker ! or BREAKING CHANGE footer | Require manual major, including before v1 |
| Unclassified runtime commit | Stop for explicit patch, minor or major |
| Only documentation, examples, tests or CI since release | Skip |
| Stable tag already on this commit | Skip |

Overrides require manual dispatch and cannot reduce a classified bump. The publisher fetches history again, checks the branch tip and creates an immutable-by-policy lightweight tag at the tested commit. A conflicting tag fails unless it already resolves to that commit. The write job never runs Terraform or module scripts.

## Consumer validation and recovery

Provide a self-contained `examples/basic/main.tf` with one module source of `"../.."`. Older modules can supply literal inputs in a top-level variables block in `tests/plan.tftest.hcl`. The smoke test installs the Git source in an empty consumer directory at the candidate SHA and again at the published tag. Both runs use backend-disabled initialization and validation. Publish leaf dependencies first and replace sibling runtime paths with pinned Git sources. Private dependencies need separate read access before adoption.

If post-publication verification fails, investigate before updating consumer pins. Revert or fix through review and issue a new version. Never move or delete the existing tag.

## Local checks

Run `make check` with Python 3.9+, Git, Terraform and actionlint 1.7.12. The linter exception covers the three GitHub.com job identity fields absent from that release. Tests use temporary Git histories, a provider-free Terraform consumer and simulated GitHub responses. Run `python3 test_smoke.py` from this directory for both sibling pilot modules with AzureRM available locally or from the registry.

## Shared Conftest check

[conftest.yml](.github/workflows/conftest.yml) checks module dependencies, provider declarations and external GitHub Actions references with read-only permissions. It uses the policy repository commit pinned in the workflow. Publish that exact commit in the public michaelbrister/terraform-policies repository before using the workflow. Publish this repository next, then replace both zero SHAs in the [caller example](examples/module-ci.yml) with the reviewed shared workflow commit.

Copy the policy job into an existing caller and add policy alongside check in the version job's needs list. Preserve the caller's release settings. No inherited secrets or Azure credentials are required.

| Input | Default | Purpose |
| --- | --- | --- |
| policy_set | module | Only module checks are supported |
| enforcement | warn | Report findings or use deny to block the downstream version job |
| working_directory | . | Relative Terraform module path. Workflow files are always read from the caller root |

Start with warn. Resolve the annotations and switch to deny in a reviewed change. Evaluation errors fail either mode. Require the policy check in branch rules if it should also block merges. Protect workflow changes through review. These static checks do not read Terraform plans.

## GitHub repository naming

Both workflows infer the provider from GitHub's caller repository. Use a non-fork repository owned by michaelbrister with the prefix `terraform-azurerm-`, `terraform-aws-` or `terraform-google-`. Template and landing-zones repositories cannot publish. Keep the GitHub vMAJOR.MINOR.PATCH tags and consume them with pinned Git sources.

Supply a complete examples/basic/main.tf for each new module, including the provider configuration it needs for backend-disabled validation. Only older Azure modules can fall back to mocked test variables. No AWS or GCP credentials are needed. The policy workflow uses the pinned provider allowlists and same-cloud Git dependencies.
