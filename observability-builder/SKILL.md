---
name: observability-builder
description: >-
  Add end-to-end observability to any service or web frontend: access logs, app logs,
  OpenTelemetry traces with function spans, metrics and dashboards, error logs, Pyroscope
  profiling, browser RUM with Grafana Faro, and LLM, agent, RAG, MCP and A2A telemetry (spend
  per user or team, in Langfuse), from one observability.yml for any language, framework,
  platform or OTLP backend, with its Helm values, schema and Docker Compose wiring; and audit
  existing telemetry for unsafe capture. Use whenever someone asks to add, fix or standardise
  observability, OpenTelemetry, tracing, logging, metrics, profiling, APM, RUM, frontend or
  real-user monitoring, Faro or LLM monitoring, to send telemetry to Grafana, Loki, Tempo,
  Prometheus, Pyroscope, Dynatrace, New Relic or Langfuse, to replace vendor APM or RUM SDKs, or
  to check telemetry for leaked secrets, PII or prompts. Not for other chart, Dockerfile or CI
  work (platform-builder), Langfuse prompt or dataset management, or installing a collector in
  a cluster.
---

# Observability Builder

This skill instruments applications against one observability standard and checks the result.
Everything it needs is in this folder:

| Folder | What it holds |
| --- | --- |
| `references/` | The standard (what every service emits and how it must behave) and the two workflows. [references/README.md](./references/README.md) is the index. |
| `assets/` | `observability.schema.json`, the JSON Schema for `observability.yml`; `java/PprofExporter.java`, a template that uploads the Java profiler's JFR as pprof ([sdk-notes](references/sdk-notes.md#java)); tested Langfuse pieces (`js/`, `go/`, `java/langfuse`); the browser RUM pieces for Grafana Faro (`js/faro`, a script-tag entry and a source-map CI script included); a starter RUM dashboard (`grafana/rum-dashboard.json`) and the generic Python + HTTP service dashboard (`grafana/python-http-service-dashboard.json`); the Helm chart pieces (`helm/`) and the local Grafana stack for Docker Compose (`compose/`) |
| `scripts/` | Stack detection, yml validation, the safety audit, API contract comparison, the overhead tests (service and browser), port holding, the per-service dashboard builder, a local telemetry receiver (with Faro and Langfuse stand-ins) and a model-provider stub |

The skill ships no per-framework templates on purpose: frameworks and SDKs change faster than
any template, so research the project's language, framework and libraries at run time from
official docs and package registries, and make the *output* match the standard. The exceptions
are the small, tested pieces in `assets/` that are hard to get right (the Langfuse exporters, the
Faro start-up and scrubber); check them against the installed versions before copying.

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

## Route the request

| Request | Action |
| --- | --- |
| `observability instrument [path]`: add or fix observability in a project | follow [the instrument steps](./references/instrument.md) |
| `observability audit [path]`: check existing telemetry and instrumentation | follow [the audit steps](./references/audit.md) |
| A question about the standard | answer from `references/`; change nothing |

## Read the standard

Read [references/README.md](./references/README.md) first, then only the pages the task needs.
Rows marked *planned* are not written yet: say so instead of inventing their content. Treat
versions and package names in the pages as examples, and look up current releases with the
project's package manager before adding anything.

## Working rules

- **The project's own rules come first.** Read its `AGENTS.md`, `CONTRIBUTING.md` and README
  before editing and follow them (env loading, logging helpers, error helpers, test commands).
  They encode lessons the standard can't know.
- **Stay in scope:** application code, `observability.yml`, the dependency manifest, the
  dashboards under `deploy/grafana/`, and the observability parts of the Helm chart and Compose
  files the project has: values and schema, the observability template and monitor, the
  telemetry env, port and mount, role guards, and the local Grafana stack
  ([references/charts.md](./references/charts.md)). Everything else in a chart, and Dockerfiles
  and CI, belong to platform-builder: hand those over as an exact list.
- **Safe by construction.** Write instrumentation that never captures secrets, raw bodies in
  spans, IDs as metric labels, unmasked emails in URL paths, values in log messages or unapproved
  baggage (an allow-list of at most 8 keys and 512 bytes)
  ([references/safe-capture.md](./references/safe-capture.md)). Personal data reaches telemetry
  only masked, through the module's shared masking helper. There is no redactor to clean up
  afterwards; the audit will flag what slips through.
- **Never cost the service its performance or security.** Stay within the overhead budget,
  proven by the overhead test, and follow the transport, credential and exposed-port rules
  ([references/overhead-and-security.md](./references/overhead-and-security.md)).
- **Every field has a class.** Each attribute, field and label is mandatory, conditional,
  recommended, optional or prohibited per location, with an owner
  ([references/data-model.md](./references/data-model.md#classification)). Identity (user,
  tenant, session) comes from trusted auth or tenant middleware after authentication, never
  from raw client headers; other identity rows are a reference catalogue, added only where the
  code has the value. Platform identity (Kubernetes, ECS or Fargate, Lambda, Cloud Run, VM,
  plain Docker) is detected, not configured
  ([references/config.md](./references/config.md#resource-per-platform)).
- **AI content is the riskiest telemetry.** Prompts, completions, tool arguments and
  retrieved documents go to Langfuse only, never the ops backend, through the module's content
  policy: `full` only where the
  data is synthetic, `off` in production unless a feature's redactor is signed off; never in
  logs or metrics ([references/signals/genai.md](./references/signals/genai.md)). Who spent
  what (user, team, conversation) comes from the app's own verified context, decided per entry
  point, and Langfuse-bound spans carry it. Never call a real model
  provider while verifying: point the client at `scripts/llm_stub.py` with a dummy key.
  Platform work in Langfuse (prompts, datasets, evaluators, score configs) follows Langfuse's
  own agent skill and live docs ([references/backends/langfuse.md](./references/backends/langfuse.md)).
- **Preserve contracts.** Keep error response bodies, routes and status codes. Ask before any
  breaking change (log or access-log format, metric names, removing a vendor SDK) and write a
  migration note.
- **Every service shows its runtime and gets a dashboard.** Each role exports its stack's process
  and runtime metrics, and ships `deploy/grafana/` JSON built from its own scrape: one per role
  where an application runs as several
  ([references/backends/grafana.md](./references/backends/grafana.md#service-dashboards)).
- **Leverage, then enforce.** Use the framework's built-in observability when it exists, never
  add a second source for the same signal, and add what the built-in lacks.
- **Research before adding a dependency:** framework built-in → official OpenTelemetry
  instrumentation → framework-official plugin → maintained community library. Reject
  deprecated, squatted or wrong-publisher packages and record where each choice came from.
- **Secrets:** never print their values; they enter configuration only through `${file:…}` or
  `${env:…}` interpolation. Never read credential files (`.npmrc`, `.env`, token files), not
  even to install a private dependency for a test
  ([instrument step 7](./references/instrument.md#7-verify)). Browser code never holds a
  telemetry backend key.
- **Pages get Grafana Faro only.** Every self-hosted Faro feature on, started from runtime
  config without blocking the render, every item through the `beforeSend` scrubber, the opaque
  user id only, `traceparent` to exact API origins only, hidden source maps. Ask which transport
  and always whether a same-origin proxy is needed
  ([references/signals/rum.md](./references/signals/rum.md)).
- **Your processes only.** When checking the app locally, stop exactly the processes you
  started, by PID, never by a name pattern. Point every exporter at the receiver or at an
  unused address before you break the config on purpose, so a failure test never reaches a real
  collector or a port another program uses.
- **No commit, push, deploy or cluster change** unless the user explicitly asks.

## Validate and report

Scripts live in this skill's `scripts/` folder and need Python 3.10+ with PyYAML; the receiver
also needs grpcio, protobuf and opentelemetry-proto, which `uv run --with` provides.

```bash
python3 scripts/detect.py <project>                       # stack and existing telemetry, as JSON
python3 scripts/validate.py <project>/observability.yml   # schema check (bundled schema) and interpolation dry run
python3 scripts/audit.py <project> --module <observability-module-path>
python3 scripts/contract.py record|compare --base <url> --requests <file> ...   # API responses before vs after
python3 scripts/hold_port.py <port>                        # take a port on every address
python3 scripts/dashboard.py <scrape> --service <name> --language <lang> --out <project>/deploy/grafana/<name>-<lang>.json
python3 scripts/overhead.py --help                         # overhead test: telemetry on vs OTEL_SDK_DISABLED=true, against the budget
node scripts/rum_overhead.mjs --help                       # browser overhead: RUM on vs off (Playwright from the project)
uv run --no-project --with grpcio --with opentelemetry-proto --with protobuf --with pyyaml \
  scripts/receive.py --out <scratch>/telemetry [--canaries <file>]   # real OTLP + Pyroscope + Faro (/collect) + Langfuse receiver
python3 scripts/llm_stub.py                                # OpenAI- and Anthropic-compatible model stub for AI features
```

Also run the project's own build and tests before and after the change where they can run,
compared suite by suite, and run the app against the receiver: only a real connection shows
whether exports arrive (instrument step 7). Report: the skill version (the ai-skills release
it was installed from, as `scripts/update_check.py` printed it), files
changed, the dashboard files, dependencies with versions and sources, the answers used, the
deployment handoff and any handoffs for platform-builder, the migration note, functions skipped by the wrappers and open
observability risks (never security or code issues outside telemetry: other review layers
own those), plus the telemetry inventory in
[instrument step 8](./references/instrument.md#8-report): metrics and labels, logging that
bypasses the logger, work outside the API, the resource and span attributes, browser RUM
(transport, features, views, budget), and, for AI features, the features, content modes,
Langfuse route and handoff.
