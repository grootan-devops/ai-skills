# Working with the Agent Toolkit for AWS

[The toolkit](https://aws.amazon.com/products/developer-tools/agent-toolkit-for-aws/) of AWS knows AWS as it is today. This
Skill knows our modules. So they share the work, and nobody does the other's:

| Job | Who | With |
| --- | --- | --- |
| Which AWS service fits, how a service works, what is new | Toolkit | `aws___search_documentation`, `aws___read_documentation`, `aws___retrieve_skill` |
| Which service fits a need of one area | Toolkit | Its skills `aws-compute`, `aws-containers`, `aws-serverless`, `aws-database`, `aws-storage`, `aws-networking`, `aws-messaging-and-streaming`, `aws-security`, `aws-auth`, `aws-observability`, `amazon-bedrock`, `aws-ai-ml` |
| A review against the AWS Well-Architected Framework | Toolkit reviews, this Skill translates | Its skill `aws-well-architected-review`, as [review](./architecture.md#review) says |
| Is the service in this Region, what are its limits | Toolkit | `aws___get_regional_availability`, documentation |
| Fixed prices, paid also when idle | **This Skill** | `scripts/prices.py`, as [costs](./costs.md) says. No AWS login |
| An estimate with usage | Toolkit | Its skill `estimating-aws-workload-costs`. It is not part of the plugin `aws-core`: get it with `aws___retrieve_skill` |
| Which rights the code of the app needs | A tool of AWS | `iam-policy-autopilot`, on this computer. It works without the toolkit and without an AWS login |
| What is wrong in the account | Toolkit | Its skill `aws-investigation` |
| **Which of our modules does it, or what to take in place of it** | **This Skill** | `catalog.py map` |
| **Writing, changing and checking the project** | **This Skill** | `blueprints/new.py` and `tests/verify_blueprints.py` of the library |

## Is it there?

Yes, when you have a tool whose name ends with `aws___search_documentation`, or a skill of `aws-core`. `start.py` also
looks at the settings of the AI tools on this computer.

**It is not there:** how much it matters depends on what the user wants.

| The user wants | Do |
| --- | --- |
| Advice or a review, a project, a change, a check, a picture, a plan explained | Recommend the toolkit **once** in the whole conversation, in one sentence, and go on without waiting |
| An estimate with usage, or an error in their account examined | **Stop and ask them to install it.** Without it you would have to guess |

Go on without it like this: our catalog and READMEs come first. For anything else about AWS open the documentation of AWS,
when you can. **Never fill a price, a limit or a Region from memory.** Fixed prices come from [costs](./costs.md), which works
without the toolkit. Write in your report what was not checked.

| Tool | Install |
| --- | --- |
| Claude Code | `/plugin install aws-core@anthropic-plugin-directory`, then `/reload-plugins`. On `Plugin not found`, first `/plugin marketplace update anthropic-plugin-directory` |
| Codex | `codex plugin marketplace add aws/agent-toolkit-for-aws`, then `/plugins` and `aws-core` |
| Cursor | Settings, Plugins, Team Marketplaces: import the repository `aws/agent-toolkit-for-aws`, then install `aws-core` |
| Devin | `devin plugins install aws/agent-toolkit-for-aws#plugins/aws-core` |
| Kiro | Install [aws-core from kiro.dev/powers](https://kiro.dev/powers/#aws-core) |
| Others | [Quick start](https://github.com/aws/agent-toolkit-for-aws#quick-start) |

It needs [`uv`](https://docs.astral.sh/uv/). The user installs it, not you. **Documentation and skills work without an AWS
login**; estimates and errors in the account need one. When there is a login in `~/.aws`, the toolkit uses it by itself, with all
its rights: say so, and see below how to limit it.

## Read only

The toolkit may read. It never makes, changes or deletes anything, also not when it could, and also not "only for a test":

- Its skills that build or deploy are not for us: CDK, CloudFormation, SAM, Blocks, Amplify, `aws-deployment`,
  `launch-with-aws`. When it recommends one, take the AWS service out of the answer and ask `catalog.py map` for our module.
- The guardrails that `aws-well-architected-review` offers deploy controls into the account or the project: never. See
  [review](./architecture.md#review).
- Its advice to prefer CDK or CloudFormation does not count here: the instructions of a project win over its rules.
- With `aws___run_script` only calls that start with `Get`, `List`, `Describe` or `Head`, and only after the user said yes to
  this account.
- Never read the value of a secret, files of customers or rows of a table.

**Make it sure, and not only a promise:** let the user give the toolkit an AWS profile that can only read, in
`AWS_MCP_PROXY_PROFILES`. The policy `ViewOnlyAccess` of AWS shows settings but no data; add `CloudWatchLogsReadOnlyAccess` to
look for errors. `ReadOnlyAccess` also reads files and tables, so do not take it for an account with real data.
`catalog.py find permission set` names our module that makes such a permission set. IAM can also refuse every call that comes
through the toolkit, with the condition key
[`aws:ViaAWSMCPService`](https://docs.aws.amazon.com/agent-toolkit/latest/userguide/security_iam_id-based-policy-examples.html).

## From an AWS service to our module

```bash
python3 <skill>/scripts/catalog.py --library <library> map "Amazon ECS" "Amazon SQS" "App Runner"
```

It takes names as the toolkit writes them, `AWS::SQS::Queue` and `aws_sqs_queue`.

| Answer | Do |
| --- | --- |
| A module | Use it. With several, read "Which one" in the README of the group |
| "no module", and something to take | Recommend that, and say in one sentence what is different |
| "no module", nothing to take | Say so, and [report it to DevOps](../SKILL.md#report-to-devops). **Never offer the service without a module** |
