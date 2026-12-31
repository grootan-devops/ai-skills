---
name: aws-tf-module-consumer
description: >-
  Turn "I am building this" into AWS infrastructure made only of the modules of the
  terraform-modules library, and look after it: advise on the architecture (which AWS
  service, which module and why), review a project or design against the AWS Well-Architected
  Framework, write the Terragrunt project for each environment, add, change or remove modules and environments, move to a
  newer release, compare rights with the code of the app, prepare the first start, explain a
  Terraform plan and find the cause of an error. Use whenever someone says what they are
  building and needs AWS infrastructure, asks which architecture, service or module to use,
  asks what it costs, wants a review, or wants to change, check, upgrade, start or
  understand a Terraform or Terragrunt project that calls these modules. Not for writing or
  changing modules, for resources outside of modules, or for applying infrastructure.
---

# AWS Terraform Module Consumer

Build and look after AWS infrastructure from existing modules. Work in the project of the user, never in the module library.

In commands, `<skill>` is the folder of this file, `<library>` the path that `start.py` prints, `<project>` the project of the user and `<tmp>` a temporary folder
outside of Git (`mktemp -d`). Stay in the project and call each script by its full path. Keep `report.json`, `needs.json` and plan files in `<tmp>`, never in the project
or the skill folder: an update cleans the skill folder, and a plan may hold secrets. Delete `plan.json` and the plan file after use.

## Check for updates first

At the start of every invocation, run `python3 <skill>/scripts/start.py --project <project, or leave it out>`. Add `--library <folder>` when the request names a
copy of the library. It does what `python3 scripts/update_check.py` does in the other skills, finds the library that fits the project, and names what is missing.

- **A copied folder** brings itself to the latest ai-skills release, without asking. On exit 3 (`SKILL.md has changed`) read this file again, then go on, and tell the
  user where the files from before are. `not updated` means that writing was not possible: tell the user why, and carry on with the installed release.
  `stopped halfway` (also exit 3): tell the user the folder with the copy that it names, and do not go on until the Skill folder is put back or installed again.
- **An update is available in a git checkout or submodule of ai-skills:** it holds all skills and its release is pinned on purpose. Tell the user the installed and
  latest release and the command it prints, and ask. Run it only on a yes, then reload this skill.
- **They decline, or it could not check:** carry on with the installed release and name it in your report.

Then act on the rest of what it says:

| It says | Do |
| --- | --- |
| `library: <path>` | That is `<library>` below |
| `This release has no ...` | Read the README index row for consuming modules and the module READMEs. Offer the newer release when it names one |
| `NOT PUBLISHED`, `No release of the library`, `library: not found` or `do not mix them` | Tell the user. Go on only with a copy of the right release, from `--library` or `$TERRAFORM_MODULES_REPO` |
| `project: uses releases ...` | All modules of a project need one release: tell the user |
| `missing: <tool>` | Ask the user to install it. Go on with what works without it, and say what did not run |
| `aws toolkit: not found` | Look at your own tools too. When it is really not there, follow [Is it there?](./references/aws-toolkit.md#is-it-there) |

## Route the request

| The user | Follow |
| --- | --- |
| Asks which architecture, AWS service or module, and wants no project yet | [design](./references/architecture.md#design) |
| Wants a project or a design reviewed or improved, also without naming Well-Architected | [review](./references/architecture.md#review) |
| Says what they build, and wants the project | [new project](./references/new-project.md) |
| Wants modules added, changed or removed, another environment, a newer release, a check, or the rights compared with the code | [change a project](./references/change-project.md) |
| Wants the first start, shows a plan, or has an error | [run a project](./references/run-project.md) |
| Asks what something costs | [costs](./references/costs.md). An estimate with usage: [the AWS toolkit](./references/aws-toolkit.md) |
| Wants a diagram of the system or of a flow | [diagrams](./references/diagrams.md) |
| Wants to see how the modules of a project are wired | `python3 <skill>/scripts/catalog.py --library <library> picture --project <project>` |
| Wants a new module, or a module changed | Not this Skill: [report to DevOps](#report-to-devops) |

## Resolve the library

`start.py` takes the first of these that is given: `--library <folder>` of this request, `$TERRAFORM_MODULES_REPO`, the release that the project pins in its
module `source`, else the latest release tag of `https://github.com/grootan-devops/terraform-modules`. A source that does not work has no substitute. Never read
`main` unless asked. The release of this Skill and the release of the library are two separate things.

## Read the library docs

Rules, layouts, module facts, defaults and upgrade steps live in the library, not here. Start at the documentation index in `<library>/README.md`, and read only
the rows that the task needs, all from `<library>`:

| For | Row of the index |
| --- | --- |
| Modules, environments, the check, the code of the app, savings in dev, the first start | Change a project: a module or an environment (`docs/change-a-project.md`) |
| A new project | Start a project for dev, uat and prod |
| Layout, states, pinning, providers, secrets, validation | Consume modules in a Terraform or Terragrunt stack |
| Accounts, Regions, sharing | Use one account or several, one Region or several, or more organizations |
| What exists, and what comes later | See which AWS modules exist, come later or are ignored |
| Upgrades | Classify a change and release it, for `MIGRATION.md`; and `CHANGELOG.md` |

For every selected module read its README, inputs, outputs, requirements and migration notes at that same release, and its code where they are not complete.

## Working rules

- **The need of the developer decides, not a blueprint.**
- **Only our modules.** No `resource` block, no module of the Terraform Registry or of somebody else, no `awscc` or Cloud Control, no CDK, CloudFormation, SAM or
  Amplify, no console, and no command that makes something. A service without a module is not an option: name what we have in place of it, or ask DevOps.
- **No override and no workaround.** Set only what belongs to the project: module `source` with its release, documented inputs, environment values, backend, state
  and provider wiring. Never copy, fork or patch a module or its internals: no override file, `null_resource`, `terraform_data`, provisioner or script.
- **A bug goes to DevOps**, also one that shows only at a plan or in a pipeline. Stop that part at once, and go on with the rest.
- **One release.** All modules of a project have the same exact `?ref=`, never a branch. Only an upgrade that `MIGRATION.md` moves module by module has two, until it is done.
- **A project that exists keeps** its layout, names, files, backends, state keys and module addresses, unless the user asks for a migration. Never split or join a
  state without saying so, and say when a state would become too broad. Leave its own resources alone, and add none.
- **You never run** `apply`, `destroy`, `import`, `taint` or a `state` command, and nothing that changes AWS. Make a plan only when the user asks and names the environment.
- **Security is no choice of an environment.** Make dev cheaper in size, never in protection.
- **A fixed price before it goes in.** Look up today's price of what you add and follow its level, as [costs](./references/costs.md)
  says. High availability and more performance stay off, also in prod, until somebody asks. Never a price from memory.
- **No secret** in a file, a command, an answer or a report. Do not commit or push unless the user asks.
- **The Agent Toolkit for AWS discovers, this Skill writes.** The toolkit only reads. Recommend it once when it is missing. It is needed only for an estimate with usage, an error
  in the account or a Well-Architected review. Never answer a question about AWS from memory.

## Look things up

```bash
python3 <skill>/scripts/catalog.py --library <library> map "Amazon ECS" "Amazon SQS"        # AWS service to our module
python3 <skill>/scripts/catalog.py --library <library> find queue worker                    # words of the need to modules, and how a blueprint solves it
python3 <skill>/scripts/catalog.py --library <library> show integration/sqs
python3 <skill>/scripts/catalog.py --library <library> plan network/vpc compute/ecs database/rds/aurora
python3 <skill>/scripts/catalog.py --library <library> values qa database/rds/aurora
python3 <skill>/scripts/catalog.py --library <library> code database/rds/aurora             # where to copy it from
python3 <skill>/scripts/catalog.py --library <library> code database/rds/aurora --input proxy endpoints  # the text of these inputs
```

`code` names the blueprint and the example to copy from. "Add a module" in `docs/change-a-project.md` says what to take from which. Read the example before you
say that a module cannot do something. Exit 2 means that the catalog is missing or cannot be read: do what it says.

## Report to DevOps

For a bug, a missing input or output, or a service without a module. For a missing setting, first search its name in the README of the module: it may say why it was
left out, and what to take in its place. Write the report ready to send:

```markdown
**Module:** <path>, release <release>
**What I wanted:** <one sentence>
**What happens:** <the exact error, or what is missing>
**How to see it again:** <the inputs of the module call, with placeholders>
**Until then:** <what in the project waits for it>
```

Take out account IDs, names of customers, domains, addresses and everything secret. Show it to the user. **They send it by mail** to `platform-engineering@grootan.com`
with the subject `[BUG][terraform-modules] <module>: <problem>`, as [CONTRIBUTING.md](https://github.com/grootan-devops/terraform-modules/blob/main/CONTRIBUTING.md)
says. The repository takes no issues. That part of the project waits for a new release: tell the user so.

## Validate and report

Validate what you changed: [check the project](./references/change-project.md#check-a-project) with the check in `<library>` of the release that it pins, or for
another layout and a release without that check "Validation" of the consuming modules row. Then report, with
what failed or did not run first: the changed environments, modules and their release, what it means for the states, what the validation proved and what it cannot
see, that nothing ran in AWS, what costs money, what a person must do now in order, and what is still open, such as gaps for DevOps.
