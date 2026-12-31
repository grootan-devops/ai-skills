# Change a project

Read the row "Change a project: a module or an environment" of the library's README index
(`docs/change-a-project.md`): it has the facts and rules for modules, environments and the check. A release without that page:
read the row for consuming modules and the module READMEs, and offer a newer release when there is one.

**Look first:** the environments, the module sources and their release, the backends and state keys, `project.hcl`,
`envs/*/env.hcl`, `stacks/` and `layers/`. Ask only what you cannot find. A project without these files has
[another layout](#a-project-with-another-layout).

## Add a module

1. Find out what is needed, with the [toolkit](./aws-toolkit.md) when it is there, then our module with `catalog.py map` or
   `find`. Show the user the module, why, and its fixed price with the
   level, as [costs](./costs.md) says, also for a feature that you turn on later. **Wait for a yes.**
2. `catalog.py show <module>` names its layer, and `catalog.py code <module>` where to copy it from. Read its README.
3. Follow "Add a module" of the library page: the call, the wiring, "Keys and rights", and when they apply "Two applies" and
   "Other accounts and Regions". The values for each environment come from `catalog.py values <environment> <module>`.
4. [Check the project](#check-a-project).

A README is long: read from the top to "Values by environment", then only the sections that you need.

## Take a module away

1. **Is it applied already?** Then this deletes it in AWS, with its data. Say so, ask what must be kept, and **wait for a yes.**
2. Is there a switch for it? Ask if it should be turned off for a while, or go for good.
3. Follow "Take a module away" of the library page: search the whole project for its name, and check what must stay.
4. In `python3 <skill>/scripts/catalog.py --library <library> picture --project <project>` look at each box that you do not
   know: a settings group such as security groups also draws an arrow to a module that does not use it.
5. [Check the project](#check-a-project) and correct its `README.md`. In your report, say first what the app no longer gets,
   then what you removed, and what you left in place with the reason.

## Add an environment

1. Ask for the name, and for the account and Region when they may differ.
2. Run it, as "Add an environment" of the library page says, from `<library>` of the release that the project pins. A release
   without `blueprints/new.py`: add the environment by hand as the others are, or offer a newer release when there is one.

   ```bash
   python3 <library>/blueprints/new.py add <project> --envs <environment>
   ```

3. Go through **all** values that it prints with the user, and name what the new environment pays while idle, as
   [costs](./costs.md#at-the-end) says. Then [check the project](#check-a-project).

## Move to a newer release

1. Get both copies of the library: `python3 <skill>/scripts/start.py --project <project>` prints the one that the project uses
   now, `python3 <skill>/scripts/start.py --release newest` the newest one.
2. See what changes for the modules of this project. Exit 1 means that the project must change, not that the command failed:

   ```bash
   python3 <skill>/scripts/catalog.py --library <new> changes --old <old> --project <project>
   ```

3. Read `MIGRATION.md` and `CHANGELOG.md` of `<new>` for every release in between, also when nothing must change.
4. When `<old>` has the check, write the report with it **before** you change anything:

   ```bash
   python3 <old>/tests/verify_blueprints.py --project <project> --report <tmp>/old.json
   ```

5. Give all modules the same new `?ref=`, and make the changes that steps 2 and 3 named. Move module by module only when
   `MIGRATION.md` says so.
6. [Check the project](#check-a-project) with `<new>`, and compare when you have the old report:

   ```bash
   python3 <new>/tests/verify_blueprints.py --project <project> --report <tmp>/new.json
   diff <(python3 -m json.tool <tmp>/old.json) <(python3 -m json.tool <tmp>/new.json)
   ```

7. Tell the user three things: what a person must do by hand, what AWS makes again, and what is only new. Apply lower
   environments first, each after its real plan: [explain it](./run-project.md#explain-a-plan).

## Check a project

```bash
python3 <library>/tests/verify_blueprints.py --project <project> --report <tmp>/report.json
```

It never calls AWS. Run it from `<library>` of the release that the project pins: it takes the
modules of that checkout, not of `?ref=`. When `start.py` says `do not mix them`, get the right copy first. A release without
this check: validate as "Validation" of the consuming modules row says, and say that nothing applied the layers.

- An error: read "Check a project" and "Errors of the check" of the library page before you change anything.
- A bug in a module goes to [DevOps](../SKILL.md#report-to-devops).
- If a tool is missing, run what you can and say what did not run.

## Compare with the code

The check does not know the code of the app. So, when you can see the code:

```bash
python3 <skill>/scripts/rights.py --report <tmp>/report.json --environment <environment> --code
```

It lists the handler, the runtime, the names of the variables, the ports and health paths, and the routes with their login.
Compare each one with the code, as "Match the code of the app" of the library page says.

## Rights of the code

"Match the code of the app" of the library page has how to read the rights that the code needs, and what to do with the result.

1. Let `iam-policy-autopilot` read the code as that section says, with its output in `<tmp>/needs.json`.
2. Compare, once for each app and its role. Without `--role` it lists the roles. Give what the tool cannot see with `--need`:

   ```bash
   python3 <skill>/scripts/rights.py --report <tmp>/report.json --environment <environment>
   python3 <skill>/scripts/rights.py --report <tmp>/report.json --environment <environment> --role <part of the name> --needs <tmp>/needs.json --need s3:GetObject
   ```

3. For `MISSING`, follow that section. Take away a right that is "not needed by the code" only when the user agrees. Then look
   at the gates that no tool compares, which the section names.

## A project with another layout

Such as native Terraform, or a Terragrunt layout of its own.

- Keep its files, names, backends, state keys and module addresses. Add the module calls as its other ones are, with the same
  exact `?ref=`. Add no `resource` block, and leave the ones that are there.
- For a new environment give it a stable state key of its own. Never join or split a state without raising it first.
- Validate the changed roots and environments as "Validation" of the consuming modules row says, and say which gate could not run.
