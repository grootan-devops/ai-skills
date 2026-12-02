---
name: terraform-module-consumer
description: >-
  Create or update Terraform and Terragrunt infrastructure configurations by
  composing existing Terraform modules. Use for consumer stacks, module inputs
  and outputs, and environment wiring; not for authoring modules, adding direct
  managed resources, or applying infrastructure.
---

# Terraform Module Consumer

Build infrastructure configurations from existing modules. Work in the consumer
repository, not in the module library. Discover the target repository, requested
environments, module source, and existing state layout before changing files. Ask
for a missing choice only when the repository and request cannot establish it.

## Check for updates first

At the start of every invocation, run `python3 scripts/update_check.py` from this skill's folder.

- **An update is available (exit 1):** tell the user the installed and latest release and the
  command it prints, and ask whether to update now. Run the update only on a yes, then reload
  this skill before you go on.
- **The installed release is unknown (exit 2, a copied install):** tell the user the latest
  release and the reinstall command it prints, and ask whether to reinstall now. Run it only
  on a yes, then reload this skill before you go on.
- **They decline, or it could not check (exit 2):** carry on with the installed release and
  name it in your report.

## Read the contracts

For every selected module, resolve its source and, for a remote source, an exact
revision, and verify both exist. Read the module's README, inputs, outputs, provider
and Terraform requirements, and migration notes at that revision; inspect the
implementation where documentation is incomplete. Use the target project's approved
module catalog when it has one; do not assume a cloud provider or the modules of any
example repository.

The composition rules — pinning, layout, one stack and state per environment,
backends and state keys, providers, secrets, lock files and validation — live in the
module library. Locate it, stopping at the first that exists: a path or repository/ref
named in the request; `$TERRAFORM_MODULES_REPO`; the repository and ref of the stack's
pinned module source; a `terraform-modules/` checkout beside this skill's directory;
otherwise the latest release tag of `https://github.com/grootan-devops/terraform-modules`
(`git ls-remote --tags`), never `main` unless asked.
Read its README documentation index and follow the row for consuming modules at that
ref, or the equivalent guide of the project's own catalog.

## Compose the stack

Follow the guide's layout for a new project; keep an existing project's layout,
naming and file organization unless the user asks for a migration. Add module calls,
never managed `resource` blocks, and leave unrelated existing resources alone. Flag a
state that would become too broad instead of silently splitting an existing one.
Preserve existing backends, state keys and module addresses.

### Strict no-override & library-first rule

- **Only configure project-specific consumer inputs.** Set module `source` with its
  pinned revision, documented module input variables, environment `terragrunt.hcl`
  inputs/locals, backend/state settings, and provider wiring. Never override, fork,
  copy, or patch module logic, module defaults/functions, or library-internal variables
  in the consumer repository (no `override.tf` / `_override.tf` files, no local copies
  of module code, and no inline managed `resource` blocks to bypass or alter module
  behavior).
- **Hard NO on consumer-level fixes for module/library bugs — even after running
  validation, `plan`, or a pipeline.** If `terraform validate`, `terragrunt`, `plan`,
  or a CI pipeline fails because of a bug, incorrect config, or rendering/expression
  defect in a module or in the module library (`terraform-modules`), **do not** override
  or work around it in the consumer repository. Every bug fix, logic fix, standard fix,
  and improvement belongs in the module library itself, never as a consumer override.
- **Stop and report to DevOps.** When a module bug, rendering defect, or missing
  capability/output blocks work, stop that part immediately and instruct the developer to
  **report it to DevOps** (naming the module source, pinned release/ref, affected
  input/output/resource, and error details).
- **No alternative approaches or external modules/libraries.** Do not switch to external
  or third-party Terraform Registry modules, external libraries, `null_resource` /
  `terraform_data` / `local-exec` workarounds, or inline `resource` blocks to bypass a
  library issue and keep things going.

## Safety

Never put literal credentials in tracked files or echo secret values into tool output
or reports. Run a plan only when the user explicitly requests one for a named
environment, and review its create, update, replace and delete actions. This skill
never runs apply, destroy, import, or direct state commands. Do not commit or push
unless requested.

## Validate and report

Run the validation the guide describes for the changed roots and environments, and
report any gate that could not run. Finish with the selected module sources and
revisions, changed environments, validation results, state implications, and
unresolved module gaps.
