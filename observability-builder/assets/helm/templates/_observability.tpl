{{- /*
Observability wiring of this chart: observability.yml, the identity annotations and the PodMonitor.
`global.observability` is where each signal goes and whether it is on; `observability` is how this
application emits. Rename the `app.` prefix to the chart's name. Needs tpl-library for tpl.podmonitor.
*/ -}}

{{/* service.name of this release: <component>-<subComponent>. */}}
{{- define "app.serviceName" -}}
{{- printf "%s-%s" .Values.component (.Values.subComponent | default "") | trimSuffix "-" -}}
{{- end }}

{{/* Deployment environment name, for the resource and the pod annotations. */}}
{{- define "app.environment" -}}
{{- $g := .Values.global.observability | default dict -}}
{{- $g.environment | default .Release.Namespace -}}
{{- end }}

{{/* "true" or "": `observability.<signal>.enabled` of this release, else global's. `false` is a choice, not unset. */}}
{{- define "app.observabilityEnabled" -}}
{{- $local := index (.root.Values.observability | default dict) .signal | default dict -}}
{{- $global := index (.root.Values.global.observability | default dict) .signal | default dict -}}
{{- $value := $global.enabled -}}
{{- if and (hasKey $local "enabled") (not (kindIs "invalid" $local.enabled)) -}}
{{- $value = $local.enabled -}}
{{- end -}}
{{- if eq (toString $value) "true" }}true{{ end -}}
{{- end }}

{{/* observability.yml of this release. */}}
{{- define "app.observabilityConfig" -}}
{{- $g := .Values.global.observability | default dict -}}
{{- $cfg := deepCopy (.Values.observability | default dict) -}}
{{- $_ := set $cfg "version" 1 -}}

{{- $otlp := $g.otlp | default dict -}}
{{- $exporter := dict
  "protocol" ($otlp.protocol | default "grpc")
  "compression" ($otlp.compression | default "gzip")
  "insecure" (eq (toString $otlp.insecure) "true")
  "headers" (deepCopy ($otlp.headers | default dict)) -}}
{{- with $otlp.endpoint }}{{ $_ := set $exporter "endpoint" . }}{{ end -}}

{{- $resource := $cfg.resource | default dict -}}
{{- $service := $resource.service | default dict -}}
{{- $_ = set $service "name" ($service.name | default "${OBS_SERVICE_NAME}") -}}
{{- $_ = set $service "namespace" (.Values.global.partOf | default "") -}}
{{- $_ = set $service "version" .Chart.AppVersion -}}
{{- $attributes := $resource.attributes | default dict -}}
{{- with $g.cluster }}{{ $_ := set $attributes "k8s.cluster.name" . }}{{ end -}}
{{- $_ = set $resource "service" $service -}}
{{- $_ = set $resource "attributes" $attributes -}}
{{- $_ = set $resource "environment" (include "app.environment" .) -}}
{{- $_ = set $cfg "resource" $resource -}}

{{- $tracing := $cfg.tracing | default dict -}}
{{- $sampler := ($g.tracing | default dict).sampler | default dict -}}
{{- $ratio := ternary 1.0 $sampler.ratio (kindIs "invalid" $sampler.ratio) -}}
{{- $_ = set $tracing "enabled" (eq (include "app.observabilityEnabled" (dict "root" . "signal" "tracing")) "true") -}}
{{- $_ = set $tracing "exporter" (merge (deepCopy $exporter) ($tracing.exporter | default dict)) -}}
{{- $_ = set $tracing "sampler" (dict "name" ($sampler.type | default "parentbased_traceidratio") "arg" (toString $ratio)) -}}
{{- $_ = set $cfg "tracing" $tracing -}}

{{- $metrics := $cfg.metrics | default dict -}}
{{- $metricsOn := eq (include "app.observabilityEnabled" (dict "root" . "signal" "metrics")) "true" -}}
{{- /* The PodMonitor settings are the chart's, not the application's */ -}}
{{- $_ = unset $metrics "scrape" -}}
{{- $_ = set $metrics "enabled" $metricsOn -}}
{{- $prometheus := $metrics.prometheus | default dict -}}
{{- $_ = set $prometheus "enabled" $metricsOn -}}
{{- $_ = set $metrics "prometheus" $prometheus -}}
{{- with $metrics.otlp }}{{ $_ := set . "exporter" (deepCopy $exporter) }}{{ end -}}
{{- $_ = set $cfg "metrics" $metrics -}}

{{- $logging := $cfg.logging | default dict -}}
{{- $gl := $g.logging | default dict -}}
{{- $_ = set $logging "format" ($gl.format | default "json") -}}
{{- $_ = set $logging "output" (deepCopy ($gl.output | default (list "stdout"))) -}}
{{- $_ = set $logging "exporter" (deepCopy $exporter) -}}
{{- $application := $logging.application | default dict -}}
{{- $_ = set $application "level" ($gl.level | default "info") -}}
{{- $_ = set $logging "application" $application -}}
{{- $_ = set $cfg "logging" $logging -}}

{{- $profiling := $cfg.profiling | default dict -}}
{{- $profileExporter := dict
  "protocol" ($profiling.protocol | default "pyroscope")
  "headers" (deepCopy ($profiling.headers | default dict)) -}}
{{- with ($g.profiling | default dict).endpoint }}{{ $_ := set $profileExporter "endpoint" . }}{{ end -}}
{{- $_ = unset $profiling "protocol" -}}
{{- $_ = unset $profiling "headers" -}}
{{- $_ = set $profiling "enabled" (eq (include "app.observabilityEnabled" (dict "root" . "signal" "profiling")) "true") -}}
{{- $_ = set $profiling "exporter" $profileExporter -}}
{{- $_ = set $cfg "profiling" $profiling -}}

{{- if hasKey $cfg "genai" -}}
{{- $genai := $cfg.genai | default dict -}}
{{- $gg := $g.genai | default dict -}}
{{- $gf := $gg.langfuse | default dict -}}
{{- $_ = set $genai "enabled" (eq (include "app.observabilityEnabled" (dict "root" . "signal" "genai")) "true") -}}
{{- $content := $genai.content | default dict -}}
{{- $_ = set $content "capture" (($gg.content | default dict).capture | default "off") -}}
{{- $_ = set $genai "content" $content -}}
{{- $langfuse := $genai.langfuse | default dict -}}
{{- range $key := list "public_key" "secret_key" }}{{ if not (index $langfuse $key) }}{{ $_ := unset $langfuse $key }}{{ end }}{{ end -}}
{{- $_ = set $langfuse "enabled" (eq (toString $gf.enabled) "true") -}}
{{- with $gf.base_url }}{{ $_ := set $langfuse "base_url" . }}{{ end -}}
{{- $_ = set $genai "langfuse" $langfuse -}}
{{- $_ = set $cfg "genai" $genai -}}
{{- end -}}

{{- if hasKey $cfg "rum" -}}
{{- $rum := $cfg.rum | default dict -}}
{{- $_ = set $rum "enabled" (eq (include "app.observabilityEnabled" (dict "root" . "signal" "rum")) "true") -}}
{{- $origins := list -}}
{{- range $origin := $rum.propagate_trace_origins }}{{ $origins = append $origins (tpl (toString $origin) $) }}{{ end -}}
{{- $_ = set $rum "propagate_trace_origins" $origins -}}
{{- /* The proxy's settings mean nothing to the other transports, and empty keys mean not set */ -}}
{{- if eq ($rum.transport | default "faro") "proxy" -}}
{{- with ($g.rum | default dict).endpoint }}{{ $_ := set $rum "upstream" . }}{{ end -}}
{{- else -}}
{{- $_ = unset $rum "api_key_file" -}}
{{- end -}}
{{- range $key := list "api_key" "api_key_file" }}{{ if not (index $rum $key) }}{{ $_ := unset $rum $key }}{{ end }}{{ end -}}
{{- $_ = set $cfg "rum" $rum -}}
{{- end -}}

{{- toYaml $cfg -}}
{{- end }}

{{/* Gives the pod the identity the application gives its telemetry, so that collected logs and metrics match. */}}
{{- define "app.podIdentity" -}}
{{- $identity := dict
  "resource.opentelemetry.io/service.name" (include "app.serviceName" .)
  "resource.opentelemetry.io/service.namespace" (.Values.global.partOf | default "")
  "resource.opentelemetry.io/service.version" .Chart.AppVersion
  "resource.opentelemetry.io/deployment.environment.name" (include "app.environment" .) -}}
{{- $_ := set .Values.pod "annotations" (merge dict (.Values.pod.annotations | default dict) $identity) -}}
{{- end }}

{{/* The PodMonitor of tpl-library, from global.observability.metrics and observability.metrics.scrape. */}}
{{- define "app.podMonitor" -}}
{{- $g := (.Values.global.observability | default dict).metrics | default dict -}}
{{- $scrape := ((.Values.observability | default dict).metrics | default dict).scrape | default dict -}}
{{- $_ := set .Values.global "metrics" (dict
  "enabled" (eq (include "app.observabilityEnabled" (dict "root" . "signal" "metrics")) "true")
  "additionalLabels" (deepCopy ($g.additionalLabels | default dict))) -}}
{{- $_ = set .Values "metrics" (deepCopy $scrape) -}}
{{- include "tpl.podmonitor" . -}}
{{- end }}
