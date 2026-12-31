# Advice on the architecture

For a developer who wants advice, not yet a change: [design](#design) says which architecture, which service and which module,
and [review](#review) looks at a project or a design that exists.

**Both follow the AWS Well-Architected Framework by default**, also when the developer does not name it.

**A module has a bug, or something is missing:** stop that part and [report it to DevOps](../SKILL.md#report-to-devops). No
workaround and no own resource.

## Design

1. **Is there code, such as "for this project"? Read it first:** `README.md`, `Dockerfile` and Compose files, the manifests of the
   packages, settings, the pipeline, and calls to databases, queues, files, mail and other services. Say in a few lines what the app
   does and needs, with the file that shows each point, and let the developer correct it. Never open files with secrets, such as `.env`.
   Is it an infrastructure project already? Then ask if they want a [review](#review).
2. **Write down the needs**, one line each, in their words. From [Find out what is missing](./new-project.md#1-find-out-what-is-missing)
   ask only the questions that change the choice, all at once, each with a proposal.
3. **Let the [toolkit](./aws-toolkit.md) choose the service**, with its skill for the area of each need. Ask it for the next
   best one too, and when that one is better.
4. **Find our module** for each service with `catalog.py map` or `find` ([Look things up](../SKILL.md#look-things-up)), read its
   README, and see with `catalog.py plan` that the modules fit together. When the toolkit and our modules differ,
   [our answer wins](./new-project.md#2-the-need-decides).
5. **Check the design against the pillars of the AWS Well-Architected Framework** before you show it, with its documentation from the
   toolkit. Improve it where our modules can, in proportion to what the app needs. What stays goes into the weak points.
6. **Answer with:**
   - One table:

     | Need | AWS service | Our module | Why this one | The next best, and when to change to it |
     | --- | --- | --- | --- | --- |

   - The [diagrams](./diagrams.md) in Mermaid: the whole system, then one for each flow.
   - The weak points, by pillar, in short sentences. They are your judgment and not a full [review](#review): say so. For cost,
     name each part with a fixed price and its level, as [costs](./costs.md) says.
   - What stays open: questions without an answer, needs without a module, and limits or prices that nobody checked.
7. **Offer to write the project:** [new project](./new-project.md#3-recommend-and-wait-for-a-yes) from step 3 on, with
   `catalog.py fit` of its step 2 to choose the blueprint.

## Review

1. **How far to look:** take what the developer names, such as "only security". They name nothing: ask that skill for a **quick**
   review of all pillars, and say so. At the end offer one pillar in depth, or full, which takes long.
2. **Run the skill `aws-well-architected-review`** of the toolkit, with `<project>` as the working directory. The project alone
   shows only module calls, so let it read `stacks/`, `layers/`, `envs/` and, in `<library>`, the README of every module that
   they call. A project with another layout: its own folders. A design: the needs, the table and the diagrams.
3. **Keep its files out of Git**, unless the user wants them there. It writes `aws-well-architected-review-report.md`, a folder
   `aws-well-architected-review-ledger/` and more into the project: add `aws-well-architected-review*` and `.wa-review-*` to
   `.git/info/exclude` of the repository. The report names weak points, so send it nowhere.
4. **Translate each finding** after its report, although that skill wants to end with the report:

   | The finding | Tell the developer |
   | --- | --- |
   | The module does it already | Where its README says so |
   | An input of a module in the project sets it | The input, as the README names it, and the value for each environment |
   | Another module of ours does it | The module, from `catalog.py map` or `find` |
   | The library leaves the setting out on purpose | The reason in the README, and what to take in its place |
   | It is about their code or their organization | What they do themselves |
   | No module or input does it, or a module has a bug | [Report it to DevOps](../SKILL.md#report-to-devops) |

5. **Take over nothing that builds.** Never pass its remediation on as CDK, CloudFormation, CLI commands or a `resource` block,
   and never let it deploy guardrails or write their files. Name what our modules do in their place, with the table above.
6. **Change the project only after a yes**, as [change a project](./change-project.md) says.

## Without the toolkit

[Recommend it once](./aws-toolkit.md#is-it-there), and go on with `catalog.py`, the module index (README index row "See which
AWS modules exist, come later or are ignored") and the documentation of AWS. **Say that no Well-Architected review was made.**
