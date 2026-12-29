// Starts Faro from the runtime config: every self-hosted feature on, the transport chosen by
// rum.transport, the scrubber last before send. Tracing (OpenTelemetry, the heaviest part) is a
// lazily loaded chunk added after start-up, so it never delays the first render.
import {
  type BrowserConfig,
  type Faro,
  faro as globalFaro,
  getWebInstrumentations,
  initializeFaro,
  type Instrumentation,
  LogLevel,
  type Transport,
} from '@grafana/faro-web-sdk';
import type { TracingInstrumentationOptions } from '@grafana/faro-web-tracing';
import type { RumConfig } from './config';
import { makeBeforeSend } from './scrub';

const LEVELS: Record<string, LogLevel> = {
  trace: LogLevel.TRACE,
  debug: LogLevel.DEBUG,
  log: LogLevel.LOG,
  info: LogLevel.INFO,
  warn: LogLevel.WARN,
  error: LogLevel.ERROR,
};

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// Exact origins only: `https://api.example.com` matches that origin and its paths, nothing else.
export function originPatterns(origins: string[]): RegExp[] {
  return origins.map((o) => new RegExp(`^${escapeRegExp(o.replace(/\/+$/, ''))}(/|$)`));
}

// ignore_urls entries mean "the URL contains this". Faro reads a string that way, but its tracing
// (OpenTelemetry) matches a string against the whole URL, so both get a pattern.
export function urlPatterns(parts: string[]): RegExp[] {
  return parts.map((p) => new RegExp(escapeRegExp(p)));
}

// Transport otlp only: needs @grafana/faro-transport-otlp-http installed. A project that doesn't use
// otlp deletes this function and its call, or the type check fails on the missing package.
async function otlpTransports(cfg: RumConfig['rum']): Promise<Transport[]> {
  const { OtlpHttpTransport } = await import('@grafana/faro-transport-otlp-http');
  const base = cfg.endpoint.replace(/\/+$/, '');
  return [
    new OtlpHttpTransport({
      logsURL: `${base}/v1/logs`,
      tracesURL: `${base}/v1/traces`,
      ...(cfg.api_key ? { apiKey: cfg.api_key } : {}),
      requestOptions: { credentials: 'omit' },
    }),
  ];
}

let pendingUserId: string | undefined;

// Call on sign-in with the opaque id from the verified session, and on sign-out with no id. Before
// Faro has started, the id is kept and applied at start-up, so an early sign-in isn't lost.
export function setRumUser(id?: string): void {
  pendingUserId = id;
  if (!globalFaro.api) return;
  if (id) globalFaro.api.setUser({ id });
  else globalFaro.api.resetUser();
}

export interface StartOptions {
  // Framework integrations, e.g. new ReactIntegration({ router: … }).
  instrumentations?: Instrumentation[];
  // The opaque id from the app's verified session; never an email, a username or a name.
  userId?: string;
  // The first view's name (a route template); later views come from the router hook.
  view?: string;
  // Replaces the standard web instrumentations, for a micro-frontend that shares a page.
  webInstrumentations?: Instrumentation[];
  // Any other Faro option: sampler, isolate, pageTracking, userActionsInstrumentation, ignoreErrors.
  // sessionTracking, consoleInstrumentation and webVitalsInstrumentation are merged over the
  // template's values. What the standard fixes can't be set here.
  faro?: Partial<
    Omit<BrowserConfig, 'app' | 'url' | 'apiKey' | 'transports' | 'instrumentations' | 'beforeSend' | 'trackGeolocation' | 'preventGlobalExposure'>
  >;
  // Extra TracingInstrumentation options (custom span attributes, routing between micro-frontends).
  // A replacement instrumentation or span processor would skip the origin list and the scrubber, so
  // neither is accepted. false: the app runs its own OpenTelemetry-JS provider, so none is added here.
  tracing?: Omit<TracingInstrumentationOptions, 'instrumentations' | 'spanProcessor'> | false;
}

export async function startRum(config: RumConfig, options: StartOptions = {}): Promise<Faro | null> {
  const { service, rum } = config;
  if (!rum.enabled) return null;
  // proxy: same origin, the proxy adds the key; faro: the receiver's public spam-filter key.
  const fetchTransport = rum.transport === 'otlp' ? undefined : { url: rum.endpoint, apiKey: rum.transport === 'faro' ? rum.api_key || undefined : undefined };
  const transports = rum.transport === 'otlp' ? await otlpTransports(rum) : undefined;

  // The caller's options go first: everything set after them is fixed or merged here.
  const faro = initializeFaro({
    ...options.faro,
    ...(fetchTransport ?? {}),
    ...(transports ? { transports } : {}),
    requestCompression: true,
    ...(options.view ? { view: { name: options.view } } : {}),
    // release selects the source-map path in faro.receiver's location blocks ({{ .Release }}).
    app: { name: service.name, namespace: service.namespace, version: service.version, release: service.version, environment: service.environment },
    instrumentations: [
      ...(options.webInstrumentations ??
        getWebInstrumentations({
          captureConsole: true,
          enablePerformanceInstrumentation: true,
          enableContentSecurityPolicyInstrumentation: true,
          trackNavigation: rum.track_navigation,
        })),
      ...(options.instrumentations ?? []),
    ],
    trackResources: options.faro?.trackResources ?? rum.track_resources,
    trackGeolocation: false,
    webVitalsInstrumentation: { reportAllChanges: false, trackAttributionSources: true, ...options.faro?.webVitalsInstrumentation },
    consoleInstrumentation: {
      disabledLevels: rum.console_disabled_levels.map((l) => LEVELS[l]).filter((l) => l !== undefined),
      // console.error becomes an error-level log; exceptions come from real errors only, once each.
      consoleErrorAsLog: true,
      serializeErrors: false,
      ...options.faro?.consoleInstrumentation,
    },
    sessionTracking: { enabled: true, persistent: false, samplingRate: rum.session_sample_rate, ...options.faro?.sessionTracking },
    batching: { enabled: true, sendTimeout: 250, itemLimit: 50 },
    dedupe: true,
    // Faro adds its own endpoint (url, or the OTLP transport's URLs) and /collect to this list.
    ignoreUrls: [...urlPatterns(rum.ignore_urls), ...(options.faro?.ignoreUrls ?? [])],
    beforeSend: makeBeforeSend({ allowedQueryParams: rum.allowed_query_params }),
    preventGlobalExposure: false,
  });

  // setRumUser can't sign an isolated instance out again, so it only takes an id given to it.
  const userId = options.userId ?? (options.faro?.isolate ? undefined : pendingUserId);
  if (userId) faro.api.setUser({ id: userId });
  const extra = options.tracing;
  if (extra === false) return faro;

  // Lazy chunk: OpenTelemetry fetch/XHR spans that carry traceparent to the listed API origins only.
  // Removed here as well: a variable of the wider type still compiles with them.
  const tracingOptions: TracingInstrumentationOptions = { ...extra };
  delete tracingOptions.instrumentations;
  delete tracingOptions.spanProcessor;
  const origins = { propagateTraceHeaderCorsUrls: originPatterns(rum.propagate_trace_origins) };
  const io = tracingOptions.instrumentationOptions;
  void import('@grafana/faro-web-tracing')
    .then(({ TracingInstrumentation }) => {
      faro.instrumentations.add(
        new TracingInstrumentation({
          ...tracingOptions,
          omitTraceContextForUnsampledSessions: true,
          // The fetch and XHR options win over the shared ones in Faro, so the list is set in all three.
          instrumentationOptions: {
            ...io,
            ...origins,
            fetchInstrumentationOptions: { ...io?.fetchInstrumentationOptions, ...origins },
            xhrInstrumentationOptions: { ...io?.xhrInstrumentationOptions, ...origins },
          },
        }),
      );
    })
    .catch(() => faro.api.pushLog(['rum tracing chunk failed to load'], { level: LogLevel.WARN }));

  return faro;
}
