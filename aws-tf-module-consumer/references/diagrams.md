# Diagrams of the answer

Every [design](./architecture.md#design) and every [recommendation](./new-project.md#3-recommend-and-wait-for-a-yes) has Mermaid
diagrams, in this order, right after its table:

1. **The whole system**, once: all parts, and how they belong together.
2. **One diagram for each flow**: what happens, step by step. A flow starts with a person, a time or an event, and ends where the
   result is. "Users upload an invoice" and "every night we read the invoices" are two flows.

Take the flows from the needs. Most systems have two to five. When there is only one flow, one diagram with its steps is enough.

## Rules

- **Three lines in each box:** what it does in the words of the developer, the AWS service, our module.
- **Every module of the table is in a diagram**, and every module in a diagram is in the table. Keys, roles, logs, alarms and the
  network are for all parts: name them in one sentence below, without arrows.
- **An arrow is what moves**: "photo", "order", "starts". Never the name of an input or output.
- **Number the steps of a flow** in their order: `1 · upload`. Not `1. upload`, which Mermaid reads as a list and does not show.
- **What goes wrong** is a dotted arrow, such as to a queue for failed messages, when the design has it. When a flow has no answer to
  a failure, say so in the weak points.
- **Draw only what you know.** Is a connection not clear, look at `catalog.py plan` or the README of the module, or ask. A part without
  a module is a box with "no module yet", and a [report to DevOps](../SKILL.md#report-to-devops).
- **At most twelve boxes** in one diagram. Split a bigger system by its flows.
- Put every label in double quotes. Do not use `end` as the name of a box. No colors, so that it can be read on dark and light.
- **One sentence below each flow** says it in words. Mermaid does not show in every tool: then the sentence and the table must be enough.

`catalog.py picture` draws something else: which output of a module goes to which input. It is for checking the wiring of a project,
and for its `README.md`. Do not show it as the answer to a design.

## Example

Users upload invoices, and a job reads them every night.

### The whole system

```mermaid
flowchart LR
  user(["User"])
  subgraph aws["AWS"]
    files["Keeps the invoices<br/>Amazon S3<br/>storage/s3/standard"]
    job["Reads the invoices<br/>AWS Batch<br/>compute/batch"]
    results["Keeps the results<br/>Amazon DynamoDB<br/>database/dynamodb"]
    mail["Tells the team<br/>Amazon SNS<br/>integration/sns"]
  end
  user -->|"invoice"| files
  files -->|"invoice"| job
  job -->|"result"| results
  job -.->|"fails"| mail
```

### Flow 1: a user uploads an invoice

```mermaid
flowchart LR
  user(["User"]) -->|"1 · asks for an upload link"| app["Your app"]
  app -->|"2 · link for a few minutes"| user
  user -->|"3 · invoice"| files["Keeps the invoices<br/>Amazon S3<br/>storage/s3/standard"]
```

The app gives the user a link, and the file goes straight to the bucket.

### Flow 2: every night the invoices are read

```mermaid
flowchart LR
  time(["Every night"]) -->|"1 · starts"| job["Reads the invoices<br/>AWS Batch<br/>compute/batch"]
  files["Keeps the invoices<br/>Amazon S3<br/>storage/s3/standard"] -->|"2 · new invoices"| job
  job -->|"3 · result"| results["Keeps the results<br/>Amazon DynamoDB<br/>database/dynamodb"]
  job -.->|"fails"| mail["Tells the team<br/>Amazon SNS<br/>integration/sns"]
```

The schedule of the job module starts it. It reads the new invoices and writes the results. When a job fails, the team gets a message.
