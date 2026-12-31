# AWS Terraform Module Consumer

A developer says "I'm building an API for a phone app, with a login and photo uploads", and
gets an AWS project made only of the modules of
[terraform-modules](https://github.com/grootan-devops/terraform-modules). The Skill then
looks after that project. [SKILL.md](./SKILL.md) is the execution policy.

```bash
npx skills add https://github.com/grootan-devops/ai-skills --skill aws-tf-module-consumer
```

## Requests

| Ask for | Result | Asks for, when missing |
| --- | --- | --- |
| "Which architecture for this?" | For each need the AWS service, our module, why, and the next best; a diagram of the system and one for each flow, the weak points and what stays open. No project yet | what it does, what it keeps, how busy it is |
| "Review this" | The findings of a Well-Architected review, each turned into what to do with our modules, your own work or a report to DevOps. Needs the AWS toolkit | nothing. It looks at all areas quickly, and offers one in depth or all of them |
| "I'm building this" | A table of modules with the reason for each, a diagram of the system and one for each flow. After a yes, the project for every environment, checked without AWS. The fixed prices with their cost levels; an estimate with usage needs the AWS toolkit | what it does and who uses it, what it keeps, how busy it is, the environments, account and Region, domain |
| "What does this cost?" | Today's fixed price of each module and environment from the public price lists of AWS, its cost level and what to do. No AWS login. Usage needs the AWS toolkit | the environment and the Region |
| "Add a queue", "take the cache away" | The change in the project, and what you must know before | the module or need, and a yes |
| "Add `uat`" | A new environment from the nearest one, with the values to look at | the account and Region, when they differ |
| "Move to the newest release" | What changes for your modules, the change, and what AWS makes again | a yes for what must be done by hand |
| "Does my app have all rights?" | The rights that the code needs, compared with the role | where the code of the app is |
| "What do I need before the first start?" | Commands that only read | nothing |
| "Explain this plan" | What is deleted, what stops and what becomes less safe | the plan as JSON, or the environment to plan |
| "Why does this fail?" | The cause, from the module READMEs and, with the toolkit, from the logs | the error, the environment and the time |

Type a request in plain words. It works on the project in the current directory when there
is one, and otherwise asks for its path. A project keeps its own layout; a new one uses the
Terragrunt layout of the library.

## Example prompts

### Design

- "What AWS architecture do you suggest for this project?" (in the folder of the app)
- "Which architecture would you use when users upload invoices and we read them every night?"
- "A queue or an event bus for our order events, and which module is that?"
- "We need search over our product manuals. Which service, which module, and why not another?"
- "Draw what happens in this project from the upload of an invoice to its result."

### New project

- "I'm building an API for a phone app with a login and photo uploads. Set it up for dev, uat and prod."
- "Write the project for the design we just agreed on."

### Change

- "Add a queue and a worker that resizes the photos."
- "We don't need the cache any more. Take it away, and tell me what gets deleted."
- "Move this project to the newest release of the modules."

### Check

- "Review this project." or "What can we do better here?"
- "Is this project secure?"
- "Does the worker have every right that its code needs? The code is in `../api`."

### Cost

- "What will surprise us on the bill?"
- "What does prod pay while nobody uses it, and what can be smaller?"

### Run and fix

- "What do I need before the first start of dev?"
- "Plan `uat` and tell me if anything gets deleted."
- "The service in dev keeps restarting since this morning. Why?"

### Module problem

- "This module fails at apply with the error below. Is it a bug? Write the report for DevOps."
- "We need a setting that this module does not have. What now?"

## What it never does

It never changes AWS and never runs `apply`, `destroy`, `import` or a `state` command. A
plan runs only when you ask and name the environment. It recommends nothing that is not one
of the library's modules. A bug or a missing module goes to DevOps, with a report that is
ready to send.

## Library and updates

The rules, layouts, module facts and upgrade steps live in the library, and the Skill reads
them there: from `--library <folder>` in your request, else `$TERRAFORM_MODULES_REPO`, else
the release that your project pins, else the latest release tag. Downloads are kept in
`~/.cache/aws-tf-module-consumer`.

The Skill checks its own release at each use. A **copied folder** (`npx skills add`) brings
itself to the latest ai-skills release without asking; the folder as it was is kept in
`~/.cache/aws-tf-module-consumer/previous`, and a write that fails puts the old files back. A **git checkout or submodule** of ai-skills is
never changed: you see the command and are asked first. Offline, nothing changes.

## Together with the Agent Toolkit for AWS

The [toolkit](https://aws.amazon.com/products/developer-tools/agent-toolkit-for-aws/) knows
AWS as it is today: services, limits, Regions, prices and errors. It discovers and only
reads; this Skill takes our module for it and writes. The Skill works without it, except for
an estimate with usage, an error in your account or a Well-Architected review. See
[references/aws-toolkit.md](./references/aws-toolkit.md).

## Local tools

The Skill needs `git`, `python3` (3.9 or later), `terraform`, `terragrunt`, `tflint`,
`trivy` and [`uv`](https://docs.astral.sh/uv/).

```bash
python3 <skill>/scripts/start.py --project <project>             # update, library, tools
python3 <skill>/scripts/update_check.py                          # only the release check that all skills share
python3 <skill>/scripts/catalog.py --library <library> find <words>   # also show, plan, values, code, fit, map, picture, problem, changes
python3 <skill>/scripts/rights.py --report <tmp>/report.json --environment dev   # rights of each role; --code, --needs, --need
python3 <skill>/scripts/plan.py <tmp>/plan.json                  # what a plan does, and what is dangerous
python3 <skill>/scripts/first_start.py --project <project> --report <tmp>/report.json
python3 <skill>/scripts/prices.py find <code> --region <region> <words>   # also services, level
```

`<skill>` is this folder, and `<tmp>` a temporary folder outside of Git. `report.json` comes from the check of the library,
`tests/verify_blueprints.py --report`. Run a script with `--help` for its options.

| File | For |
| --- | --- |
| [`references/architecture.md`](./references/architecture.md) | Advice on the architecture, and reviews |
| [`references/diagrams.md`](./references/diagrams.md) | How to draw the system and its flows |
| [`references/new-project.md`](./references/new-project.md) | From the idea to the project |
| [`references/change-project.md`](./references/change-project.md) | Modules, environments, releases, the check, rights |
| [`references/run-project.md`](./references/run-project.md) | First start, plans, errors |
| [`references/costs.md`](./references/costs.md) | Fixed prices and their levels |
| [`references/aws-toolkit.md`](./references/aws-toolkit.md) | Who does what with the AWS toolkit |

## Maintainer regression checks

From the `ai-skills` repository root. They need `git`, and no network and no AWS:

```bash
python3 -m unittest discover -s aws-tf-module-consumer/scripts/tests -v
python3 -m unittest discover -s platform-builder/core/scripts/tests -v   # the shared update check
```

## Ownership

- `scripts/start.py` owns the self-update and the choice of the library.
- `scripts/update_check.py` is the identical copy of
  `platform-builder/core/scripts/update_check.py`: change it there first.
- `scripts/catalog.py` reads `modules/aws/catalog.json` of the library, and only the
  `schema` versions that it knows.
- `scripts/prices.py` owns the reading of the AWS price lists and the cost levels: change a level in `LEVELS` at its top,
  nowhere else. It keeps the lists for a week in `~/.cache/aws-tf-module-consumer/prices`. No list of prices is kept here.
- The library owns every rule, default and module fact. This folder holds procedures,
  scripts and pointers to the library's README documentation index.
