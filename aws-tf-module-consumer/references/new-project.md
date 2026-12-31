# From "I am building this" to a project

The developer says what they build. You find out the little that you must know, recommend, and after a yes write a project for
every environment.

## Which library you have

Look for `blueprints/new.py` and `modules/aws/catalog.json` in `<library>`.

- **Both are there:** read "Start a project for dev, uat and prod" of its README index, and `docs/aws-module-guide.md`. Do not
  read all modules.
- **They are missing:** tell the user that this release has no ready start, no catalog and no check of the layers. When they
  have a copy of a newer release, run `start.py` again with `--library <folder>` and go on with that one.
- **Otherwise** work by hand. Skip the `catalog.py` and `new.py` steps below. Choose the modules from the module index that the
  README documentation index names, and their READMEs. Write the project as the row "Consume modules in a Terraform or
  Terragrunt stack" says, and check it as "Validation" there says. Steps 1, 3 and 6 stay, and in your report say that
  nothing applied the layers.

## 1. Find out what is missing

Look first: the repository of the app often shows the language, a `Dockerfile`, the database, the port, and which AWS services
it calls. Then ask **only what you cannot see, all at once, at most six questions, each with a proposal**:

| Question | Why it matters | Proposal when they do not know |
| --- | --- | --- |
| What does it do, and who uses it: the internet, the company, or other programs? | Public or private, login, firewall | Private |
| What does it keep: records, files, tables for reports? Personal data? | Which database, backups, rights | One database, private buckets |
| How much and how often: always busy, office hours, a few times a day? | Servers or pay by use, and the price | Pay by use |
| Which environments? | Folders and values | dev, uat, prod |
| Which AWS account and Region? All environments in one, or some apart? | Where it lives | One account and one Region for all |
| Which domain? | Certificate and names | None yet: a placeholder. Say what that stops, see "Before the first start" in `docs/change-a-project.md` |

Only when it applies, as part of the same questions:

| They have | Ask |
| --- | --- |
| Only employees, or an office | How do they reach AWS: a company VPN, and where does it end (transit gateway, VPN connection, client VPN)? Which addresses do they come from? |
| Users who log in | May anybody sign up, or are they invited? Must everybody use an authenticator app, such as staff who see data of others? Without an answer, never require it: keep what the README of the module does by default |
| Mail to people | Which domain and sender, and who reads the answers and bounces? |
| Events or messages | Who receives them? Without a receiver a message is lost |
| Files or personal data | How long must it stay, and when must it go? |
| Files that people send | On which path, and how big? |
| Another company or account that needs something | Its account ID, better the ARN of its role, and which environments it really needs |
| Containers, or functions with own libraries | Can they be built for ARM? It is the [default](./costs.md#keep-it-small). Look at the `Dockerfile` and the pipeline first |
| Alarms | Which mailbox? |

**One account or several, and do they work together?** Read the row "Use one account or several, one Region or several, or more
organizations" and "Add an environment" in `docs/change-a-project.md`, say the difference in one sentence, and take what they
choose.

**Ask this one separately, and always:** are the services that watch a whole account set up already for these accounts, and
should an environment be left out, such as dev? "Add an environment" in `docs/change-a-project.md` says which services these
are, where they belong and what leaving one out needs.

## 2. The need decides

Work from what the developer needs, never from what a blueprint has.

1. **Write down the needs**, one line each, in their words: "users upload photos", "a report every night". Leave out what nobody
   asked for.
2. **Let the [toolkit](./aws-toolkit.md) discover**, when it is there, with its skill for the area of each need: which AWS
   services fit it today, their limits, and if they are in the Region. Ask it about the need, not about our modules. Leave its
   CDK and CloudFormation answers aside.
3. **Find our module for each need:**

   ```bash
   python3 <skill>/scripts/catalog.py --library <library> map <service> <service>
   python3 <skill>/scripts/catalog.py --library <library> find <words of the need>
   python3 <skill>/scripts/catalog.py --library <library> code <the modules that you found>
   ```

   `find` also shows how a blueprint solves such a need. `code` shows what a module can do besides: look at "only there" for a
   feature that meets a need without another module. Several fit? "Which one" in the README of the group, and what the developer
   said about time, load and price, decide. **Our answer wins:** when the toolkit prefers another service than the module that we
   have for the same need, take ours, and name the difference only when the developer would notice it.
4. **Now look for a head start:**

   ```bash
   python3 <skill>/scripts/catalog.py --library <library> fit <all modules that you need>
   ```

   It names the nearest blueprints and the one that has most of what you need, what to add and what to **take away**, and in
   which stack of a blueprint the missing modules are wired already. Take the blank one when the others have more to take away
   than they help. Read the README of the blueprint: it may solve the need in another way than you planned. One app of one team
   is one project, also when it needs parts of two blueprints. Two systems that live apart are two projects.
5. See how they fit:

   ```bash
   python3 <skill>/scripts/catalog.py --library <library> plan <all modules that you need>
   ```

   It shows how they connect, which rights they offer, what costs money while nobody uses it, and which required inputs nobody
   fills yet.

**Each module needs a need.** One that stands for no line of step 1 goes out, also when the blueprint has it. Keys, alarms,
logs, and the firewall and certificate of something public are never "not needed".

## 3. Recommend, and wait for a yes

Show this, and stop:

1. **One table:**

   | What you need | Module | Why this one, and the features to turn on | Fixed price a month, and its level |
   | --- | --- | --- | --- |

2. **The [diagrams](./diagrams.md)** in Mermaid: the whole system, then one for each flow. Copy those of a design that you agreed on
   before, and correct what changed.
3. **The fixed price of each environment**, looked up and held to the levels as [costs](./costs.md) says. **For a month with
   usage** take the skill `estimating-aws-workload-costs` of the toolkit: give it the services, the Region, the sizes from
   `catalog.py values <environment> <module>`, and how much the app is used. It needs an AWS login that may read prices; the user
   decides that. Name what you assumed, and say that it is an estimate. **Without the toolkit give the fixed prices only**, and
   offer the estimate for when it is installed.
4. **In short sentences:** what it does not have, and the next best choice of ours; what differs between the environments, and that
   security is the same in all of them; what they must have or do by hand, such as accounts, domain, image and secrets.

After the project is written, the report of the check has the exact sizes: correct the estimate when it differs.

## 4. Write the project

```bash
python3 <library>/blueprints/new.py <blueprint> <folder> \
  --application <name> --region <region> --envs <environments> --accounts <account ID> --version <release of the library>
```

- `new.py --help` names the blueprints and the environments. More Regions or one account for each environment: the accounts and
  Regions row of the README index.
- **Each project needs its own `--application`.** Look for one that exists in the same accounts.
- The tool lists the values that must be set. Set those that you know. Leave a placeholder for the rest and name it in your
  report. Never invent an account ID, a domain or an ARN.
- Take the folder of the user. If it is not empty, the tool stops: ask.
- It also writes `AGENTS.md` and `CLAUDE.md` for every AI tool that works there later. Leave them in.
- **A blueprint has no programs.** The README of the project says what they get and must do. Tell the user, and write no program
  unless they ask.

Then fit it to the need: [take away](./change-project.md#take-a-module-away) what `fit` named, and
[add](./change-project.md#add-a-module) what is missing. **The sizes too:** set them from what the developer said about load, time
and money. To save money in dev, follow "Save money in dev" of `docs/change-a-project.md`; for a shared network or cluster,
"Add an environment". At the end correct `README.md` of the project: what you added, the steps, what each environment has, and
the diagrams of step 3, and the wiring
from `catalog.py picture --project <folder>`.

## 5. Prove it

1. [Check the project](./change-project.md#check-a-project), with `--report`.
2. [Compare it with the code](./change-project.md#compare-with-the-code) and [the rights](./change-project.md#rights-of-the-code),
   when you can see it. If not, name for the developer the handler, variables, ports and routes that their code must have, and
   what each role may do.
3. Write the commands for [the first start](./run-project.md#before-the-first-start).

## 6. Report

1. What is in the folder: layers, environments, modules with their release.
2. Placeholders that are left, with file and name.
3. What a person does now, in order: limits first, because they take days, then the steps of `README.md` of the project, the
   secrets that they write themselves, and the release of their code.
4. What was proved with invented answers, and that **nothing ran in AWS**.
5. The estimate, what costs money while nobody uses it, and how to stop it in dev.
