#!/usr/bin/env python3
"""Grafana metrics dashboard of one service, built from what its `/metrics` really exposes.

    dashboard.py <scrape.prom>... --service orders-api --language python \
        --out deploy/grafana/orders-api-python.json
    dashboard.py <worker.prom> --service orders --role worker --filter 'container="orders-worker"' \
        --language python --out deploy/grafana/orders-worker.json

An application deployed as several roles under one name (web, worker, scheduler, websocket) gets
one dashboard per role, from that role's scrape and filtered to it. A panel is written only when the scrape has its metric family, so a dashboard has no panel that
stays empty by construction. `--all` writes every panel of a language: the generic reference in
`assets/grafana/`. Histogram queries work for classic and native histograms. Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

LANGUAGES = {"python": "Python", "node": "Node.js", "go": "Go", "java": "Java", "rust": "Rust"}
# Runtime families that are detail: no panel, and no note about it
DETAIL = ("go_", "jvm_", "nodejs_", "python_", "process_", "system_", "scrape_", "promhttp_", "target_")
RATE = "[$__rate_interval]"
# In a query: @S is the label selector, @N the selector of the cluster's own metrics, @I the instance label.


class Panel:
    def __init__(self, title: str, unit: str, targets: list, kind: str = "timeseries", width: int = 8, **extra):
        """`targets` are (family, query, legend); family None: the query needs no family of the service."""
        self.title, self.unit, self.targets, self.kind, self.width, self.extra = (
            title, unit, targets, kind, width, extra)


def total(metric: str, by: str = "", extra: str = "") -> str:
    """Rate of a histogram's observations."""
    selector = f"{{@S{extra}}}"
    group = f"sum by ({by})" if by else "sum"
    return (f"({group} (histogram_count(rate({metric}{selector}{RATE}))) "
            f"or {group} (rate({metric}_count{selector}{RATE})))")


def quantile(q: float, metric: str, by: str = "") -> str:
    native = f"sum by ({by})" if by else "sum"
    classic = f"sum by (le, {by})" if by else "sum by (le)"
    return (f"histogram_quantile({q}, {native} (rate({metric}{{@S}}{RATE}))) "
            f"or histogram_quantile({q}, {classic} (rate({metric}_bucket{{@S}}{RATE})))")


def rate(metric: str, by: str = "") -> str:
    return f"sum{f' by ({by})' if by else ''} (rate({metric}{{@S}}{RATE}))"


def now(metric: str, by: str = "@I") -> str:
    return f"sum{f' by ({by})' if by else ''} ({metric}{{@S}})"


HTTP = "http_server_request_duration_seconds"
CLIENT = "http_client_request_duration_seconds"
ALL_5XX = f'({total(HTTP, extra=", status_code=~\"5..\"")} or vector(0)) / {total(HTTP)}'


def overview(language: str) -> list[Panel]:
    memory = ("jvm_memory_used_bytes", now("jvm_memory_used_bytes", ""), "") if language == "java" else (
        "process_resident_memory_bytes", now("process_resident_memory_bytes", ""), "")
    return [
        Panel("Targets up", "short", [(None, "sum(up{@S})", "")], "stat", 4),
        Panel("Requests / s", "reqps", [("http_server_requests_total", rate("http_server_requests_total"), "")],
              "stat", 4),
        Panel("5xx ratio", "percentunit", [(HTTP, ALL_5XX, "")], "stat", 4),
        Panel("p95 latency", "s", [(HTTP, quantile(0.95, HTTP), "")], "stat", 4),
        Panel("JVM memory used" if language == "java" else "Memory (RSS)", "bytes", [memory], "stat", 4),
        Panel("Restarts in range", "short",
              [("@pods", "sum(increase(kube_pod_container_status_restarts_total{@N}[$__range]))", "")], "stat", 4),
    ]


def http_rows() -> list[Panel]:
    by_route = "method, route, status_code"
    return [
        Panel("Requests by route", "reqps",
              [("http_server_requests_total", f"topk(15, {rate('http_server_requests_total', 'method, route')})",
                "{{method}} {{route}}")], width=12),
        Panel("Responses by status code", "reqps", [(HTTP, total(HTTP, "status_code"), "{{status_code}}")], width=12),
        Panel("Server errors (5xx) by route", "reqps",
              [(HTTP, f'{total(HTTP, by_route, ", status_code=~\"5..\"")} > 0', "{{status_code}} {{method}} {{route}}")]),
        Panel("Client errors (4xx) by route", "reqps",
              [(HTTP, f'topk(10, {total(HTTP, by_route, ", status_code=~\"4..\"")} > 0)',
                "{{status_code}} {{method}} {{route}}")]),
        Panel("Requests in flight", "short",
              [("http_server_active_requests", now("http_server_active_requests"), "{{@I}}")]),
        Panel("Latency percentiles", "s",
              [(HTTP, quantile(q, HTTP), f"p{int(q * 100)}") for q in (0.5, 0.95, 0.99)]),
        Panel("p95 latency by route", "s",
              [(HTTP, f"topk(10, {quantile(0.95, HTTP, 'method, route')})", "{{method}} {{route}}")], width=16),
        Panel("Latency distribution", "s",
              [(HTTP, f"sum(increase({HTTP}{{@S}}{RATE})) or sum by (le) (increase({HTTP}_bucket{{@S}}{RATE}))",
                "{{le}}")], "heatmap", 12),
        Panel("Failed health probes", "short",
              [("app_health_probe_failures_total",
                f"sum by (probe, dependency) (increase(app_health_probe_failures_total{{@S}}{RATE}))",
                "{{probe}} {{dependency}}")], width=6),
        Panel("Sign-in attempts", "short",
              [("auth_attempts_total", f"sum by (method, result) (increase(auth_attempts_total{{@S}}{RATE}))",
                "{{method}} {{result}}")], width=6),
    ]


def outbound() -> list[Panel]:
    return [
        Panel("Calls by service", "reqps", [(CLIENT, total(CLIENT, "service"), "{{service}}")]),
        Panel("Failed calls (no response or 5xx)", "reqps",
              [(CLIENT, f'{total(CLIENT, "service, status_code", ", status_code=~\"error|5..\"")} > 0',
                "{{service}} {{status_code}}")]),
        Panel("p95 latency by service", "s", [(CLIENT, quantile(0.95, CLIENT, "service"), "{{service}}")]),
        Panel("p95 latency by call", "s",
              [(CLIENT, f"topk(10, {quantile(0.95, CLIENT, 'service, method, route')})",
                "{{service}} {{method}} {{route}}")], width=16),
        Panel("Calls in flight", "short",
              [("http_client_active_requests", now("http_client_active_requests", "service"), "{{service}}")]),
    ]


def runtime(language: str) -> list[Panel]:
    cpu = ("process_cpu_usage", "sum by (@I) (process_cpu_usage{@S})", "{{@I}}") if language == "java" else (
        "process_cpu_seconds_total", rate("process_cpu_seconds_total", "@I"), "{{@I}}")
    threads = {"go": "go_threads", "java": "jvm_threads_live_threads"}.get(language, "process_threads")
    opened, limit = ("process_files_open_files", "process_files_max_files") if language == "java" else (
        "process_open_fds", "process_max_fds")
    panels = [
        Panel("Process CPU", "percentunit" if language == "java" else "none", [cpu]),
        Panel("Resident memory", "bytes",
              [("process_resident_memory_bytes", now("process_resident_memory_bytes"), "{{@I}}")]),
        Panel("Threads", "short", [(threads, now(threads), "{{@I}}")]),
        Panel("Open file descriptors", "short", [(opened, now(opened), "{{@I}}")]),
        Panel("File descriptors used of the limit", "percentunit",
              [(limit, f"{now(opened)} / {now(limit)}", "{{@I}}")]),
        Panel("Time since process start", "s",
              [("process_start_time_seconds", "time() - max by (@I) (process_start_time_seconds{@S})", "{{@I}}")]),
    ]
    if language == "python":
        panels += [
            Panel("Virtual memory", "bytes",
                  [("process_virtual_memory_bytes", now("process_virtual_memory_bytes"), "{{@I}}")]),
            Panel("GC collections by generation", "ops",
                  [("python_gc_collections_total", rate("python_gc_collections_total", "generation"),
                    "generation {{generation}}")]),
            Panel("GC objects collected", "ops",
                  [("python_gc_objects_collected_total", rate("python_gc_objects_collected_total", "generation"),
                    "generation {{generation}}")]),
            Panel("GC uncollectable objects", "short",
                  [("python_gc_objects_uncollectable_total",
                    f"sum by (@I) (increase(python_gc_objects_uncollectable_total{{@S}}{RATE}))", "{{@I}}")]),
            Panel("Python version", "none",
                  [("python_info", "max by (@I, implementation, version) (python_info{@S})", "")], "table"),
        ]
    elif language == "node":
        panels += [
            Panel("Event loop lag", "s",
                  [("nodejs_eventloop_lag_seconds", "max by (@I) (nodejs_eventloop_lag_seconds{@S})", "{{@I}}"),
                   ("nodejs_eventloop_lag_p99_seconds", "max by (@I) (nodejs_eventloop_lag_p99_seconds{@S})",
                    "p99 {{@I}}")]),
            Panel("Heap", "bytes",
                  [("nodejs_heap_size_used_bytes", now("nodejs_heap_size_used_bytes"), "used {{@I}}"),
                   ("nodejs_heap_size_total_bytes", now("nodejs_heap_size_total_bytes"), "total {{@I}}"),
                   ("nodejs_external_memory_bytes", now("nodejs_external_memory_bytes"), "external {{@I}}")]),
            Panel("GC time by kind", "percentunit",
                  [("nodejs_gc_duration_seconds",
                    f"sum by (kind) (histogram_sum(rate(nodejs_gc_duration_seconds{{@S}}{RATE}))) "
                    f"or {rate('nodejs_gc_duration_seconds_sum', 'kind')}", "{{kind}}")]),
            Panel("p95 GC duration", "s",
                  [("nodejs_gc_duration_seconds", quantile(0.95, "nodejs_gc_duration_seconds", "kind"), "{{kind}}")]),
            Panel("Active handles and resources", "short",
                  [("nodejs_active_handles_total", now("nodejs_active_handles_total"), "handles {{@I}}"),
                   ("nodejs_active_resources_total", now("nodejs_active_resources_total"), "resources {{@I}}")]),
        ]
    elif language == "go":
        panels += [
            Panel("Goroutines", "short", [("go_goroutines", now("go_goroutines"), "{{@I}}")]),
            Panel("Heap", "bytes",
                  [("go_memstats_heap_alloc_bytes", now("go_memstats_heap_alloc_bytes"), "allocated {{@I}}"),
                   ("go_memstats_heap_inuse_bytes", now("go_memstats_heap_inuse_bytes"), "in use {{@I}}")]),
            Panel("Allocation rate", "Bps",
                  [("go_memstats_alloc_bytes_total", rate("go_memstats_alloc_bytes_total", "@I"), "{{@I}}")]),
            Panel("GC time", "percentunit",
                  [("go_gc_duration_seconds", rate("go_gc_duration_seconds_sum", "@I"), "{{@I}}")]),
            Panel("Longest GC pause", "s",
                  # Prometheus 3 stores the quantile "1" as "1.0"
                  [("go_gc_duration_seconds", 'max by (@I) (go_gc_duration_seconds{@S, quantile=~"1|1[.]0"})',
                    "{{@I}}")]),
        ]
    elif language == "java":
        heap, nonheap = '{@S, area="heap"}', '{@S, area="nonheap"}'
        panels += [
            Panel("Heap", "bytes",
                  [("jvm_memory_used_bytes", f"sum by (@I) (jvm_memory_used_bytes{heap})", "used {{@I}}"),
                   ("jvm_memory_max_bytes", f"sum by (@I) (jvm_memory_max_bytes{heap} > 0)", "max {{@I}}")]),
            Panel("Non-heap memory", "bytes",
                  [("jvm_memory_used_bytes", f"sum by (@I) (jvm_memory_used_bytes{nonheap})", "{{@I}}")]),
            Panel("GC pause time", "percentunit",
                  [("jvm_gc_pause_seconds", rate("jvm_gc_pause_seconds_sum", "gc"), "{{gc}}")]),
            Panel("Longest GC pause", "s",
                  [("jvm_gc_pause_seconds_max", "max by (@I) (jvm_gc_pause_seconds_max{@S})", "{{@I}}")]),
            Panel("Threads by state", "short",
                  [("jvm_threads_states_threads", now("jvm_threads_states_threads", "state"), "{{state}}")]),
            Panel("Classes loaded", "short",
                  [("jvm_classes_loaded_classes", now("jvm_classes_loaded_classes"), "{{@I}}")]),
        ]
    return panels


def pods() -> list[Panel]:
    """cAdvisor and kube-state-metrics: the cluster's metrics of the service's pods."""
    containers = '{@N, container!="", container!="POD"}'

    def limit(resource: str) -> str:
        return f'max by (container) (kube_pod_container_resource_limits{{@N, resource="{resource}"}})'

    def panel(title: str, unit: str, queries: list, width: int) -> Panel:
        return Panel(title, unit, [("@pods", query, legend) for query, legend in queries], width=width)

    return [
        panel("Container CPU", "none",
              [(f"sum by (pod, container) (rate(container_cpu_usage_seconds_total{containers}{RATE}))",
                "{{pod}} {{container}}"), (limit("cpu"), "limit {{container}}")], 12),
        panel("Container memory (working set)", "bytes",
              [(f"sum by (pod, container) (container_memory_working_set_bytes{containers})", "{{pod}} {{container}}"),
               (limit("memory"), "limit {{container}}")], 12),
        panel("CPU throttled periods", "percentunit",
              [(f"sum by (pod, container) (rate(container_cpu_cfs_throttled_periods_total{containers}{RATE})) / "
                f"sum by (pod, container) (rate(container_cpu_cfs_periods_total{containers}{RATE}))",
                "{{pod}} {{container}}")], 8),
        panel("Container restarts", "short",
              [(f"sum by (pod, container) (increase(kube_pod_container_status_restarts_total{{@N}}{RATE})) > 0",
                "{{pod}} {{container}}")], 8),
        panel("Network", "Bps",
              [(f"sum by (pod) (rate(container_network_receive_bytes_total{{@N}}{RATE}))", "{{pod}} received"),
               (f"sum by (pod) (rate(container_network_transmit_bytes_total{{@N}}{RATE}))", "{{pod}} sent")], 8),
    ]


def database() -> list[Panel]:
    wait = "db_pool_wait_duration_seconds"
    return [
        Panel("Pool connections", "short",
              [(name, now(name, ""), name.removeprefix("db_pool_connections").strip("_") or "open")
               for name in ("db_pool_connections", "db_pool_connections_active", "db_pool_connections_idle",
                            "db_pool_connections_waiting")], width=12),
        Panel("p95 wait for a connection", "s", [(wait, quantile(0.95, wait), "p95")], width=12),
    ]


def jobs() -> list[Panel]:
    messages, duration, handled = "messaging_messages_total", "job_duration_seconds", "messaging_process_duration_seconds"
    return [
        Panel("Messages by queue and outcome", "ops",
              [(messages, rate(messages, "destination, operation, outcome"),
                "{{destination}} {{operation}} {{outcome}}")]),
        Panel("p95 message processing time", "s",
              [(handled, quantile(0.95, handled, "destination"), "{{destination}}")]),
        Panel("Job runs by outcome", "ops", [("job_runs_total", rate("job_runs_total", "outcome"), "{{outcome}}")]),
        Panel("Job runs by job", "ops",
              [("job_runs_total", f"topk(10, {rate('job_runs_total', 'job_name')})", "{{job_name}}")]),
        Panel("Failed job runs by job", "short",
              [("job_runs_total", "topk(10, sum by (job_name) (increase(job_runs_total{@S, outcome!=\"success\"}"
                f"{RATE})) > 0)", "{{job_name}}")]),
        Panel("p95 job duration", "s",
              [(duration, f"topk(10, {quantile(0.95, duration, 'job_name')})", "{{job_name}}")]),
    ]


def websocket() -> list[Panel]:
    def counters(names: list) -> list:
        return [(name, rate(name), legend) for name, legend in names]

    return [
        Panel("Open connections", "short", [("websocket_connections", now("websocket_connections"), "{{@I}}")]),
        Panel("Connections and disconnections", "ops", counters(
            [("websocket_connections_total", "accepted"), ("websocket_disconnections_total", "closed")])),
        Panel("Messages and errors", "ops", counters(
            [("websocket_messages_received_total", "received"), ("websocket_messages_sent_total", "sent"),
             ("websocket_send_errors_total", "send errors"), ("websocket_receive_errors_total", "receive errors")])),
    ]


def calls() -> list[Panel]:
    """RPC, AI, MCP and A2A traffic: one rate and one latency panel each."""
    panels = []
    for title, metric, by in (
            ("RPC served", "rpc_server_duration_seconds", "method, status_code"),
            ("RPC calls", "rpc_client_duration_seconds", "method, status_code"),
            ("Model calls", "gen_ai_client_operation_duration_seconds", "model, operation, outcome"),
            ("MCP served", "mcp_server_operation_duration_seconds", "method, target, outcome"),
            ("MCP calls", "mcp_client_operation_duration_seconds", "server, method, target, outcome"),
            ("A2A served", "a2a_server_request_duration_seconds", "agent, method, outcome"),
            ("A2A calls", "a2a_client_request_duration_seconds", "agent, method, outcome")):
        legend = " ".join(f"{{{{{label.strip()}}}}}" for label in by.split(","))
        panels += [Panel(title, "ops", [(metric, total(metric, by), legend)], width=12),
                   Panel(f"p95 duration: {title}", "s", [(metric, quantile(0.95, metric, by), legend)], width=12)]
    tokens = "gen_ai_client_tokens_total"
    panels.append(Panel("Model tokens", "short",
                        [(tokens, rate(tokens, "model, token_type"), "{{model}} {{token_type}}")], width=12))
    return panels


def catalogue(language: str) -> list[tuple[str, list[Panel], bool]]:
    """(row title, panels, collapsed in the generic reference)."""
    return [
        ("Overview", overview(language), False),
        ("HTTP requests", http_rows(), False),
        ("Outbound calls", outbound(), False),
        (f"{LANGUAGES[language]} runtime and process", runtime(language), False),
        ("Pod resources (cAdvisor and kube-state-metrics)", pods(), False),
        ("Database pool", database(), True),
        ("Jobs and queues", jobs(), True),
        ("WebSocket", websocket(), True),
        ("RPC, AI, MCP and A2A", calls(), True),
    ]


def parse(text: str) -> dict[str, dict]:
    """Families of a text-format scrape: {name: {"type": ..., "labels": set}}."""
    families: dict[str, dict] = {}
    for line in text.splitlines():
        typed = re.match(r"# TYPE (\S+) (\S+)", line)
        if typed:
            name, kind = typed.groups()
            if kind == "counter" and not name.endswith("_total"):
                name += "_total"
            families.setdefault(name, {"type": kind, "labels": set()})
            continue
        sample = re.match(r"([A-Za-z_:][\w:]*)(?:\{(.*)\})?\s", line)
        if not sample:
            continue
        name = sample.group(1)
        base = re.sub(r"_(bucket|sum|count|max)$", "", name)
        family = families.get(name) or families.get(base)
        if family:
            labels = re.findall(r'(\w+)="(?:[^"\\]|\\.)*"', sample.group(2) or "")
            family["labels"].update(set(labels) - {"le", "quantile", "pid"})
    return families


def app_panels(families: dict[str, dict]) -> list[Panel]:
    """The service's own `app_*` metrics, which no catalogue can name."""
    panels = []
    for name, family in sorted(families.items()):
        if not name.startswith("app_") or name.endswith("_created") or name == "app_health_probe_failures_total":
            continue
        by = ", ".join(sorted(family["labels"]))
        legend = " ".join(f"{{{{{label}}}}}" for label in sorted(family["labels"]))
        if family["type"] == "counter":
            panels.append(Panel(name, "ops", [(name, rate(name, by), legend)]))
        elif family["type"] == "histogram":
            panels.append(Panel(f"p95 {name}", "s" if name.endswith("_seconds") else "short",
                                [(name, quantile(0.95, name, by), legend)]))
        else:
            panels.append(Panel(name, "bytes" if name.endswith("_bytes") else "short",
                                [(name, now(name, by), legend)]))
    return panels


def variables(language: str, kubernetes: bool, families: dict | None, role: str = "") -> list[dict]:
    info = {"python": "python_info", "node": "nodejs_version_info", "go": "go_info", "java": "jvm_info",
            "rust": "process_start_time_seconds"}[language]
    if families is not None and info not in families:
        info = next((n for n in ("process_start_time_seconds", "http_server_requests_total") if n in families), info)

    def query(name: str, label: str, title: str, matchers: str = "", **extra) -> dict:
        matchers = ", ".join(m for m in (role, matchers) if m)
        definition = f"label_values({info}{f'{{{matchers}}}' if matchers else ''}, {label})"
        return {"name": name, "label": title, "type": "query", "datasource": datasource(), "refresh": 2, "sort": 1,
                "definition": definition, "query": {"query": definition, "refId": name}, **extra}

    every = {"multi": True, "includeAll": True, "current": {"text": "All", "value": "$__all"}}
    out = [{"name": "datasource", "label": "Data source", "type": "datasource", "query": "prometheus"}]
    if kubernetes:
        return out + [query("namespace", "namespace", "Namespace"),
                      query("job", "job", "Service", 'namespace=~"$namespace"'),
                      query("pod", "pod", "Pod", 'namespace=~"$namespace", job=~"$job"', **every)]
    return out + [query("job", "job", "Service"), query("instance", "instance", "Instance", 'job=~"$job"', **every)]


def datasource() -> dict:
    return {"type": "prometheus", "uid": "${datasource}"}


def build(language: str, title: str, uid: str, families: dict | None, kubernetes: bool = True,
          role: str = "") -> dict:
    """The dashboard; `families` None keeps every panel. `role` is a label matcher that selects one role."""
    selector = 'namespace=~"$namespace", job=~"$job", pod=~"$pod"' if kubernetes else (
        'job=~"$job", instance=~"$instance"')
    # The cluster's metrics have no component label: the Pod variable, filtered to the role, narrows them
    selector = f"{role}, {selector}" if role else selector
    instance = "pod" if kubernetes else "instance"

    def fill(text: str) -> str:
        return text.replace("@S", selector).replace("@N", 'namespace=~"$namespace", pod=~"$pod"').replace(
            "@I", instance)

    def present(family: str | None) -> bool:
        if family == "@pods":
            return kubernetes
        return family is None or families is None or family in families

    rows = catalogue(language)
    if families is not None:
        rows.insert(4, ("Application", app_panels(families), False))
    panels, y, number = [], 0, 0
    for name, wanted, collapsed in rows:
        chosen = [(panel, targets) for panel in wanted
                  if (targets := [t for t in panel.targets if present(t[0])])]
        # A row of "Targets up" alone says nothing
        if not chosen:
            continue
        collapsed = collapsed and families is None
        number += 1
        row = {"type": "row", "title": name, "id": number, "collapsed": collapsed,
               "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}
        panels.append(row)
        y, x, tallest = y + 1, 0, 0
        for panel, targets in chosen:
            height = 4 if panel.kind == "stat" else 8
            if x + panel.width > 24:
                x, y, tallest = 0, y + tallest, 0
            number += 1
            entry = {
                "type": panel.kind, "title": panel.title, "id": number, "datasource": datasource(),
                "gridPos": {"x": x, "y": y, "w": panel.width, "h": height},
                "targets": [{"refId": "ABCDEFGH"[i], "datasource": datasource(), "expr": fill(expr),
                             "legendFormat": fill(legend)} for i, (_, expr, legend) in enumerate(targets)],
                "fieldConfig": {"defaults": {"unit": panel.unit}, "overrides": []}, "options": {}, **panel.extra,
            }
            if panel.kind == "heatmap":
                entry["targets"][0]["format"] = "heatmap"
                entry["options"] = {"calculate": False, "yAxis": {"unit": "s"}}
            elif panel.kind == "table":
                entry["targets"][0].update(instant=True, format="table")
                entry["transformations"] = [{"id": "organize", "options": {
                    "excludeByName": {"Time": True, "Value": True}}}]
            elif panel.kind == "stat":
                entry["options"] = {"reduceOptions": {"calcs": ["lastNotNull"]}}
            (row["panels"] if collapsed else panels).append(entry)
            x, tallest = x + panel.width, max(tallest, height)
        y += tallest
    return {
        "uid": uid, "title": title,
        "description": "Ops metrics of one service: the observability-builder metric names, the runtime's own "
                       "and, on Kubernetes, the pods' resources. Needs the labels the scrape sets "
                       f"({'namespace, job, pod' if kubernetes else 'job, instance'}).",
        "tags": [language, "http", "observability"], "schemaVersion": 41, "editable": True, "graphTooltip": 1,
        "time": {"from": "now-6h", "to": "now"}, "refresh": "1m",
        "templating": {"list": variables(language, kubernetes, families, role)}, "panels": panels,
    }


def uncovered(families: dict[str, dict], dashboard: dict) -> list[str]:
    queries = json.dumps(dashboard)
    return sorted(name for name in families if not name.startswith(DETAIL) and not name.endswith("_created")
                  and not re.search(rf"\b{re.escape(name)}(_bucket|_count|_sum)?\b", queries))


def identifier(service: str | None, suffix: str, reference: bool) -> str:
    """The uid: Grafana takes 40 characters, and two long names must not end up the same."""
    uid = f"{suffix}-http-service" if reference else re.sub(r"[^\w-]+", "-", f"{service}-{suffix}")
    return uid if len(uid) <= 40 else f"{uid[:31]}-{hashlib.sha256(uid.encode()).hexdigest()[:8]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scrapes", nargs="*", type=Path, help="/metrics of the service, saved after real traffic")
    parser.add_argument("--language", required=True, choices=sorted(LANGUAGES))
    parser.add_argument("--service", help="service.name, or the application's name with --role")
    parser.add_argument("--role", help="one role of an application whose roles share a name: web, worker, ...")
    parser.add_argument("--filter", metavar="MATCHER",
                        help="the label matcher that selects the role, e.g. 'container=\"shop-worker\"'")
    parser.add_argument("--all", action="store_true", help="every panel of the language (the generic reference)")
    parser.add_argument("--platform", choices=("kubernetes", "other"), default="kubernetes")
    parser.add_argument("--out", type=Path, help="default: stdout")
    args = parser.parse_args(argv)
    if args.all == bool(args.scrapes) or (not args.all and not args.service):
        parser.error("give either --all, or the scrape files and --service")
    if bool(args.role) != bool(args.filter) or (args.role and args.all):
        parser.error("--role and --filter go together, with a scrape of that role")
    if args.filter and not re.fullmatch(r'[A-Za-z_]\w*(=|=~)"[^"]*"', args.filter):
        parser.error("--filter is one label matcher: label=\"value\" or label=~\"regex\"")
    families = None
    if not args.all:
        families = parse("\n".join(path.read_text(encoding="utf-8") for path in args.scrapes))
        if not families:
            parser.error("the scrape has no metric family; save the text of /metrics")
    name = LANGUAGES[args.language]
    title = f"{name} HTTP service" if args.all else (
        f"{args.service} {args.role} ({name})" if args.role else f"{args.service} ({name})")
    dashboard = build(args.language, title, identifier(args.service, args.role or args.language, args.all), families,
                      args.platform == "kubernetes", args.filter or "")
    text = json.dumps(dashboard, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    if families and (missing := uncovered(families, dashboard)):
        print("No panel for: " + ", ".join(missing), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
