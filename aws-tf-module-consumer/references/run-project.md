# Start a project, explain a plan, find an error

A person or the pipeline applies. You prepare the commands, read what comes back, and explain it.

## Before the first start

```bash
python3 <skill>/scripts/first_start.py --project <project> --report <tmp>/report.json
```

It writes commands that only read: placeholders that are left, the right account, zone, images, mail, and the limits that this
project needs at its busiest. `report.json` comes from the [check](./change-project.md#check-a-project).

1. Read "Before the first start" of `docs/change-a-project.md`: limits to raise early, and the steps that Terraform cannot do.
   Put both into your list.
2. The user runs the commands, or you do with the toolkit after they said yes to this account. Ask the toolkit if every service
   is in the Region: `aws___get_regional_availability`.
3. Then follow the steps in `README.md` of the project, one at a time, lower environments first. Wait for the result of each.

## Explain a plan

The user makes it, or you do when they ask for a plan and name the environment. In the folder of the layer:

```bash
d=$(mktemp -d) && terragrunt plan -out="$d/plan.tfplan" && terragrunt show -json "$d/plan.tfplan" > "$d/plan.json" && echo "$d"
```

Then you read it, with `<tmp>` as the folder that the command printed, and delete the two files:

```bash
python3 <skill>/scripts/plan.py <tmp>/plan.json
rm <tmp>/plan.tfplan <tmp>/plan.json
```

**A plan may contain secrets:** do not open the files yourself, and do not send them anywhere.

| It says | Tell the user |
| --- | --- |
| `DATA IS LOST` | **Stop.** Name what is deleted and why, in one sentence each: "This deletes the table with your orders, because its key changed". Read "Lifecycle and Recreation" in the README of the module for a way without loss. Go on only after a clear yes to exactly this |
| `LESS SAFE` | What becomes open or unprotected. Ask if they meant it |
| `CAN STOP FOR A MOMENT` | What stops, and about when to do it |
| Nothing | "Nothing is lost and nothing stops", and what is new |

Then say in your own words what the parts "changed settings" and "new" list. For a new module "At a glance" in its README says
if it costs money while nobody uses it. If the plan has more than the user changed, find out why before anything else.

## Find an error

Ask first for the exact error, the environment and the time, when you do not have them. An error of the check of the project:
read "Errors of the check" in `docs/change-a-project.md`.

1. **What does the README say?**

   ```bash
   python3 <skill>/scripts/catalog.py --library <library> problem "<the error>" --project <project>
   ```

2. **What does the account say?** The skill `aws-investigation` of the toolkit reads logs and events,
   [read only](./aws-toolkit.md#read-only). Give it the environment, the time, and the name of the resource from `report.json`.
3. **Name the cause** and what you saw that proves it. Without proof say "probably", and how to find out.
4. **Where is the fix?**

   | Cause | Do |
   | --- | --- |
   | A value of the project | Change it, and [check](./change-project.md#check-a-project) |
   | A missing right | [Compare the rights](./change-project.md#rights-of-the-code) |
   | A limit, a domain that is not verified, a missing image or secret | The user, with the exact command |
   | The code of the app | Say where. This Skill does not change it |
   | A module | [DevOps](../SKILL.md#report-to-devops). No workaround |

Never change something in AWS by hand to get further.
