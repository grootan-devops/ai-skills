# Helm charts and Docker Compose

What a service's deployment files provide so that its observability works, and how the skill
writes them. Where the project has a Helm chart or Compose files, `observability instrument`
changes their **observability parts**; application code and the observability module never
render manifests.

| The skill writes | platform-builder keeps |
| --- | --- |
| `global.observability` and `observability` in the values, with their schema | the rest of the chart: images, ports the app serves, routes, resources, probes, storage |
| the observability template, the pod annotations and the PodMonitor wiring | new charts, library upgrades, chart README and tests |
| the telemetry env, metrics port and `observability.yml` mount of each container | Dockerfiles and CI |
| `observability` guards in role values files | GitOps environments and their values |
| `docker-compose.grafana.yaml` and its files under `deploy/local/` | the project's base Compose file |

A project without a chart or Compose file gets neither; creating one is not instrumentation.

## Requirements

| # | The chart provides | Why |
| --- | --- | --- |
| 1 | `observability.yml` from a ConfigMap, mounted at `/etc/observability/observability.yml`, with `OBSERVABILITY_CONFIG` pointing at it | one config file per environment ([config.md](config.md), [layout.md](layout.md)) |
| 2 | backend tokens from Secrets, mounted as files (for example under `/var/run/secrets/observability/`) and referenced in the yml as `${file:/var/run/secrets/observability/<name>}` | secrets never sit in the ConfigMap or in literal env values |
| 3 | downward-API env: pod name, namespace and node name, never the pod UID; the container's own name (`K8S_CONTAINER_NAME`), which the downward API has no field for; where several clusters send to one backend, also the cluster's name, from a cluster-level value | the yml adds them to the resource, and the collector matches telemetry to its pod by namespace and pod name ([data-model.md](data-model.md#instance-identity-per-platform)) |
| 4 | pod annotations `resource.opentelemetry.io/service.name`, `…/service.namespace`, `…/service.version` and `…/deployment.environment.name`, rendered from the same values as the yml's resource, plus one for every other attribute the yml's `resource.attributes` sets beyond the pod identity (`…/<attribute>`) | collector-derived telemetry (stdout logs, scraped metrics, eBPF data) gets the same identity as the SDK's: the yml's resource reaches only what the SDK sends ([data-model.md](data-model.md)) |
| 5 | a named metrics port (for example `http-metrics` on 9464) on the container, and a PodMonitor or ServiceMonitor for `/metrics` on it | Prometheus or the collector discovers and scrapes the endpoint the yml declares ([signals/metrics.md](signals/metrics.md)) |
| 6 | colourised logs switched off | colour codes break `json` and `plain` parsing |
| 7 | `/metrics` and the health endpoints kept off public ingress | they are internal; the ingress routes application paths only |
| 8 | a termination grace period longer than the telemetry flush timeout plus request draining | SIGTERM flushes queued telemetry before the pod is killed |
| 9 | for services that call a model: the Langfuse keys from a Secret, mounted as files without a trailing newline (`/var/run/secrets/observability/langfuse-public-key`, `…/langfuse-secret-key`); content capture `full` only in environments whose data is synthetic, `off` or `redacted` in production; egress to the Langfuse host | content stays out of production unless a feature's redactor is signed off; keys never sit in the ConfigMap ([signals/genai.md](signals/genai.md)) |

## Helm

The files in [`assets/helm/`](../assets/helm) are a tested starting point for a chart built on
[helm-tpl-library](https://github.com/grootan-devops/helm-tpl-library):

| Asset | Goes to |
| --- | --- |
| `values.yaml` | merged into `chart/values.yaml` |
| `values.schema.json` | merged into `chart/values.schema.json` |
| `templates/_observability.tpl` | `chart/templates/`, with the `app.` prefix renamed to the chart's name |
| `values.worker.yaml` | the guard of a role that has no pages, in `chart/values.<role>.yaml` |

`chart/templates/manifest.yaml` then needs three lines:

```yaml
{{- include "app.podIdentity" . }}
{{- include "tpl.deployment" . }}
---
{{- include "app.podMonitor" . }}
```

**The design of the values.**

- `global.observability` is *where* each signal goes and *whether* it is on. Environments set
  it, and it holds the collector, receiver and Langfuse addresses.
- The top-level `observability` is *how* this application emits, and is normally the same in
  every environment. The exception is `rum.endpoint` with transport `faro`: it is the public
  address the pages post to, so each environment overrides it.
- Each signal has one switch, `global.observability.<signal>.enabled`. A release may override it
  with `observability.<signal>.enabled`, and only a role that can't use a signal does.
- Everything is off by default except logs.
- No `version` key: the template writes `version: 1` into `observability.yml`.
- Secrets appear only as `${NAME}` or `${file:/path}`, in the values too. The schema rejects a
  literal Langfuse secret key.

**Keep the chart's shape.** Merge key by key into the file as it is; never rewrite or reorder it.

- Block YAML only, nested readable keys, every setting listed, also the ones at their default.
- `global.observability` goes after `global.additionalLabels`, before `partOf`; each leaf has
  `# --` and `# @section -- Observability Settings`, as in the asset.
- The top-level `observability` goes before `restartPolicy`, with `# --`, `# @section --` and
  `# @default -- Check values.yaml` above it, and a comment at the end of every setting's line.
  Align those comments in one column, as the rest of the chart does.
- `containers.<name>` keys and `mounts.configmap.observability` go where the chart's own order
  has them. Add to an existing `env` list or `configmapEnvs` block; don't replace it.
- Delete `genai` for a service that calls no model and `rum` for one that serves no pages, with
  their `global.observability` and schema entries. Put the service's real probe and API docs
  paths in the three `exclude_paths` lists.
- Regenerate the chart README with the chart's own command.

**Every container that runs the application** (each entry of `containers`, `jobs` and
`cronjobs`) gets the env, the mount and `OBS_SERVICE_NAME`. `K8S_CONTAINER_NAME` is that
container's rendered name. A job has no metrics port and no monitor.

**A chart that already has `global.tracing`, `global.metrics` or a `metrics:` block** moves
their values to `global.observability` and `observability.metrics.scrape`. Environment values
change with it, so ask first and put it in the migration note.

**Per role.** `chart/values.<role>.yaml` sets `observability.<signal>.enabled: false` for a
signal the role can't use, for example `rum` on a worker or scheduler, and `profiling` where
the profiler can't see the work (an event-loop process). A role values file reaches a release
only when the deployment passes it. Where a GitOps tool passes one values file per release,
put the same keys in that release's own values: in its environment file, or as the Argo CD
Application's `helm.valuesObject` or parameters. Check the rendered `observability.yml` of
each role.

**Another chart library, or none.** The values, the schema and the `app.observabilityConfig`,
`app.serviceName`, `app.environment` and `app.observabilityEnabled` helpers work in any chart.
Put `app.observabilityConfig` in a ConfigMap, and write the annotations, env, port, mount and
monitor in the chart's own templates from the table above.

**Check the render.** For the default values, everything on and each role:

```bash
helm lint chart && helm template rel chart -f <values> > <scratch>/render.yaml
# save data["observability.yml"] of the ConfigMap, then:
OBS_SERVICE_NAME=<name> python3 scripts/validate.py <scratch>/observability.yml
```

The default render has logs only and no PodMonitor. A misspelt key under `observability` or
`global.observability` fails `helm lint`.

## Docker Compose

Where the project has a Compose file, copy [`assets/compose/`](../assets/compose) next to it
and leave the base file as it is:

| File | What it does |
| --- | --- |
| `docker-compose.grafana.yaml` | override: mounts `observability.yml`, adds Grafana Alloy and `grafana/otel-lgtm` (Grafana, Loki, Tempo, Prometheus, Pyroscope) |
| `deploy/local/observability.yml` | every signal on, pointing at the stack's Alloy |
| `deploy/local/config.alloy` | container logs, OTLP, metrics scrape, profiles and browser receiver |
| `deploy/local/grafana-tempo.yaml` | Tempo data source with the links to logs and profiles |

Then change the example names to the project's: the Compose project (`checkout`), the services
(`api`, `worker`), each `OBS_SERVICE_NAME`, the namespace (`commerce`) and the scrape targets.
The service name in `config.alloy` must equal `OBS_SERVICE_NAME`, or logs and traces don't link.
Remove the `rum` block and the browser receiver where no service serves pages. The image tags
are the ones the files were tested with; check for newer releases.

```bash
COMPOSE_FILE=docker-compose.yaml:docker-compose.grafana.yaml docker compose config -q
COMPOSE_FILE=docker-compose.yaml:docker-compose.grafana.yaml docker compose up -d
```

Then in Grafana (`http://localhost:3000`) check that each service's logs, traces, metrics and
profiles arrive under its name. This stack is for development only: Grafana listens on
loopback, and Alloy reads the Docker socket.

## Workload notes

- **Jobs and CronJobs:** the annotations and env go on the Job's pod template; there is no
  metrics port and no monitor, because nothing scrapes a process that exits. Keep finished pods
  long enough for the collector to read their last log lines
  ([workloads/batch.md](workloads/batch.md)).
- **Collector address:** `global.observability.otlp.endpoint` and the other addresses there are
  what an environment changes.
- **AI services on the collector route:** the Langfuse keys go to the collector's Secret
  instead of the app's (the app keeps them only for scores or for app code that uses the module's
  client); the collector's
  receiver takes larger messages; the optional gateway for whole traces is a StatefulSet of at
  least two replicas with a headless Service and read access to its endpoints
  ([collector](collector/README.md#genai-routing)).

Outside Kubernetes there is no chart: on ECS, Lambda, Cloud Run, a VM or plain Docker the
deployment sets only the `OBS_*` values the yml reads, and the SDK's platform detectors add the
platform rows ([config.md](config.md#resource-per-platform)).

## Handoff list

What stays outside the chart files the skill writes goes in the report, for whoever owns it:

```text
Deployment handoff — <service>
[ ] Secret <name>/<key> exists and is mounted at /var/run/secrets/observability/<file>
[ ] Environment values: global.observability addresses and the signals to switch on
[ ] Role releases that get one values file: their observability.<signal>.enabled guards
[ ] Collector, Prometheus monitor selector labels and dashboards in place
[ ] Colour off: <variable or flag>
[ ] Ingress routes application paths only: no /metrics, no health paths
[ ] Termination grace period ≥ flush timeout + request draining
[ ] AI services: Langfuse Secret without trailing newlines; egress to the Langfuse host
```

## Verify

- The rendered chart contains the mount, the env, the annotations, the port and the monitor,
  and its `observability.yml` passes `validate.py`.
- `docker compose config` succeeds, and the local stack shows every enabled signal.
- In the cluster, the identity checks pass: one resource on traces, scraped metrics,
  stdout logs and profiles ([acceptance.md](acceptance.md),
  [collector](collector/README.md)).

[Documentation index](README.md)
