# Browser RUM recipes

Options on top of the [browser RUM](rum.md) standard: when to use each one and how. Everything
here works with open-source Alloy, Loki, Tempo and Grafana. The snippets use the
[Faro templates](../../assets/js/faro/README.md): `startRum(cfg, options)` passes `options.faro`
to `initializeFaro` and `options.tracing` to `TracingInstrumentation`.

Checked in a headless browser against Alloy 1.23, Loki 3.7 and Tempo 3.1 with Faro 2.18.0.

| Need | Recipe |
| --- | --- |
| Send your own events, logs, measurements and errors | [Custom signals](#custom-signals) |
| Name a business action, or keep a control out of actions | [User actions](#user-actions) |
| Group pages with ids in the path | [Pages and views](#pages-and-views) |
| Stop recording a noisy URL | [Ignored URLs](#ignored-urls) |
| Keep a session across tabs, add session fields | [Sessions](#sessions) |
| Cut volume, drop bots | [Sampling](#sampling) |
| Cut error noise, read "Script error." | [Errors](#errors) |
| Read objects passed to `console.error` | [Console errors](#console-errors) |
| React Router 4, 5 or 6, component timings | [React](#react) |
| Custom spans, join a page load to the server | [Tracing extras](#tracing-extras) |
| The app already has OpenTelemetry-JS | [Own OpenTelemetry-JS provider](#own-opentelemetry-js-provider) |
| Several front ends on one page | [Micro-frontends](#micro-frontends) |
| The app can't bundle | [Script tag](#script-tag), [proxy injection](#injection-by-a-reverse-proxy) |
| Readable stack traces | [Source maps in CI](#source-maps-in-ci) |
| A content security policy that may block things | [CSP](#content-security-policy) |

## Custom signals

Use them for business steps the automatic instrumentation can't know about. Names are bounded
(`checkout_started`, never `checkout_started_order_77`), values are allow-listed, never personal
data.

```ts
import { faro } from '@grafana/faro-web-sdk';

// A step happened. kind=event, event_name, event_data_cart_size.
faro.api.pushEvent('checkout_started', { cart_size: '3' });
// Something worth reading later. kind=log, message="payment retried 2", context_provider.
faro.api.pushLog(['payment retried', 2], { context: { provider: 'acme' } });
// A number to chart. kind=measurement, type, results, duration_ms (also value_*), context_index.
faro.api.pushMeasurement({ type: 'search', values: { results: 12, duration_ms: 84 } }, { context: { index: 'products' } });
// A handled failure. kind=exception, type, value, context_*.
faro.api.pushError(new Error('card declined'), { type: 'PaymentError', context: { step: 'pay' } });
```

- With `dedupe` on, a record identical to the one before it is dropped. Pass
  `{ skipDedupe: true }` (the last argument) when two identical records are both real.
- `pushError` also takes `originalError`, `stackFrames`, `spanContext`, `fingerprint` and
  `fatal`. An `error.cause` arrives as `context_cause`. `faro.receiver` drops `fingerprint` and
  `fatal`; the template's scrubber keeps them ([below](rum.md#what-faroreceiver-drops)).

## User actions

An action groups what one interaction caused (requests, errors, events) under one name, with a
duration.

```html
<button data-faro-user-action-name="apply-coupon">Apply</button>
<!-- Its result shows up late: wait 600 ms for it instead of 100 (1000 at most). -->
<button data-faro-user-action-name="export-report" data-faro-user-action-timeout="600">Export</button>
<!-- A click here starts nothing, although it sits inside a named element. -->
<div data-faro-user-action-name="open-card"><a data-faro-user-action-name="" href="/help">?</a></div>
```

```ts
// From code, when no click or key press starts the step.
faro.api.startUserAction('apply-coupon', { source: 'api' });
// Keep some telemetry out of actions, or wait longer for every action.
void startRum(cfg, { faro: { userActionsInstrumentation: { excludeItem: (item) => item.type === 'log', initialActivityTimeout: 200 } } });
```

- **Start:** a pointer or key press on an element (or inside one) with the attribute, or
  `startUserAction`.
- **End:** automatic, once requests and DOM changes stop. An action with no activity within the
  timeout (100 ms by default, at most 1000 ms) is **cancelled**: no `faro.user.action` event is
  sent, and what happened meanwhile is sent without the action name. There is no public call to
  end or cancel one.
- **One at a time:** `startUserAction` returns `undefined` while another action runs, and Faro
  logs an internal error.
- **Excluding:** leave the attribute off, or set it empty on a child. `excludeItem` filters
  telemetry, not elements. Web vitals are never part of an action.
- **In Loki:** `event_name=faro.user.action` with `event_data_userActionName` and
  `event_data_userActionDuration`. Events inside it carry `event_data_action_name` and `_id`,
  exceptions and logs `context_action_name` and `_id` (through the template's scrubber). The id
  is one per execution: the dashboard counts erroneous actions with it.

## Pages and views

`view_name` is what the app calls the screen (`faro.api.setView`); `page_id` and `page_url` come
from the address. Give paths with ids one `page_id`:

```ts
void startRum(cfg, {
  faro: { pageTracking: { generatePageId: (location) => location.pathname.replace(/\/\d+(?=\/|$)/g, '/:id') } },
});
```

Call `faro.api.setPage(id)` only for a step the address doesn't show, such as a wizard, and
know the cost: after `setPage`, `page_url` **stops following navigation**, so every later record
keeps the address at the time of the call. Prefer `setView` for in-page steps.

## Ignored URLs

`rum.ignore_urls` entries mean "the URL contains this text". They apply to fetch spans and
resource timings. The receiver and `/collect` are ignored already.

```yaml
rum:
  ignore_urls:
    - /api/heartbeat
    - analytics.example.com
```

In code, `options.faro.ignoreUrls` also takes regular expressions, for example
`[/\/poll\/\d+$/]`. A string there is matched against the whole URL by the tracing
instrumentation but as "contains" by Faro itself, so pass a `RegExp`.

## Sessions

```ts
void startRum(cfg, {
  faro: {
    sessionTracking: {
      persistent: true, // localStorage: the same session in every tab and after a restart
      session: { attributes: { plan: 'free' } }, // on every record as session_attr_plan
      onSessionChange: (previous, next) => console.info('rum session', previous?.id, next.id),
    },
  },
});

// Later: keep what is there, add one. setSession replaces the whole object.
const session = faro.api.getSession();
faro.api.setSession({ ...session, attributes: { ...session?.attributes, tenant_tier: 'gold' } });
```

- A session ends after 15 minutes without activity or 4 hours in total. The next one sends
  `session_extend` with `session_attr_previousSession`.
- `persistent: true` writes to `localStorage`: check the project's consent rules first. The
  template's default is `sessionStorage` (one session per tab).
- Attributes are low-cardinality facts (plan, tenant tier), never an email or a name.

## Sampling

Sampling is decided once per session and stored with it: a session is sent whole or not at all.
`rum.session_sample_rate` covers a plain percentage. A `sampler` replaces it and returns a rate
from 0 to 1.

```ts
const rate = cfg.rum.session_sample_rate;
const isBot = () => navigator.webdriver || /bot|crawler|spider|headless|lighthouse/i.test(navigator.userAgent);

void startRum(cfg, {
  faro: {
    sessionTracking: {
      sampler: ({ metas }) => {
        if (isBot()) return 0; // nothing sent, no traceparent either
        if (metas.page?.url?.includes('/checkout')) return 1; // the pages that matter: all sessions
        return metas.app?.environment === 'production' ? rate : 1;
      },
    },
  },
});
```

- The rule sees the page the session **started** on; a later visit to `/checkout` doesn't change
  the decision.
- A bot check in the page is a volume filter, not a security control: it catches honest
  crawlers and test browsers, not a client that lies. An end-to-end test that expects RUM data
  must not be filtered by it.

## Errors

```ts
void startRum(cfg, { faro: { ignoreErrors: [/ResizeObserver loop/, 'Extension context invalidated'] } });
```

A string matches when the message contains it. Ignore only known third-party noise.

**"Script error."** is all a browser tells a page about an error in a script from another
origin. To get the real message and stack, load the script with `crossorigin="anonymous"` and
have its server send `Access-Control-Allow-Origin`:

```html
<script src="https://cdn.example.com/widget.js" crossorigin="anonymous"></script>
```

Without the header the script then fails to load, so change both together. For a script you
don't control, ignore `'Script error.'` only if it is noise.

## Console errors

`console.error` becomes an error log. An `Error` as the first argument keeps its message, type
and stack; any other object reads `[object Object]`. Keep `serializeErrors: false`:
`serializeErrors: true` turns a later `Error` argument into `{}`. To read plain objects, pass a
serialiser that picks fields. Don't stringify whole objects: the scrubber redacts by field name,
and a JSON string has no field names left.

```ts
const SAFE_FIELDS = ['name', 'message', 'code', 'status'];
const errorSerializer = (args: unknown[]): string =>
  args
    .map((a) =>
      typeof a === 'object' && a !== null
        ? SAFE_FIELDS.filter((k) => k in a).map((k) => `${k}=${String((a as Record<string, unknown>)[k])}`).join(' ') || '[object]'
        : String(a))
    .join(' ');

void startRum(cfg, { faro: { consoleInstrumentation: { errorSerializer } } });
```

## React

React Router 7 and 8 data routers are in the template (`react.tsx`). For the others, pass another
`ReactIntegration` and set the view yourself: none of these integrations calls `setView`.

React Router 4 and 5 (`createReactRouterV4Options` or `createReactRouterV5Options`):

```tsx
const history = createBrowserHistory();
void startRum(cfg, { instrumentations: [new ReactIntegration({ router: createReactRouterV5Options({ history, Route }) })] });
const viewOf = (path: string) => ROUTES.find((route) => matchPath(path, { path: route, exact: true })) ?? 'unmatched';
history.listen((location) => faro.api.setView({ name: viewOf(location.pathname) }));
// <Router history={history}><Switch><FaroRoute path="/orders/:id" component={Order} />…
```

Their `route_change` event is sent when the user **leaves** a route and describes that route
(`event_data_route`, `event_data_url`), so the last one is never sent. Count views from
`view_changed`.

React Router 6 with `<BrowserRouter>`:

```tsx
void startRum(cfg, { instrumentations: [new ReactIntegration({ router: createReactRouterV6Options({
  createRoutesFromChildren, matchRoutes, Routes, useLocation, useNavigationType }) })] });

function View() { // rendered inside <BrowserRouter>
  const { pathname } = useLocation();
  useEffect(() => faro.api.setView({ name: matchRoutes(ROUTES, pathname)?.at(-1)?.route.path ?? 'unmatched' }), [pathname]);
  return null;
}
// <FaroRoutes> replaces <Routes>.
```

A React Router 6 data router (`createBrowserRouter`) uses `createReactRouterV6DataOptions` and
`withFaroRouterInstrumentation`, the same shape as the template's `instrumentRouter` (type-check
it; this variant was not run here).

**Component timings.** `FaroProfiler` (or `withFaroProfiler(Component, { name })`) sends
**spans** to Tempo: `componentMount`, `componentUpdate` when `updateProps` change, and
`componentRender`, which ends only at unmount. It needs `ReactIntegration` in the
instrumentations **and** tracing already loaded when the component is created; the template
loads tracing lazily, so components mounted in the first moments record nothing. Use it on a few
suspect screens, not on every component.

```tsx
<FaroProfiler name="CartPage" updateProps={{ items }}><Cart items={items} /></FaroProfiler>
```

## Tracing extras

Custom span attributes and resource attributes go through `options.tracing`; custom spans use
the tracer Faro set up:

```ts
void startRum(cfg, {
  tracing: {
    resourceAttributes: { 'app.team': 'web' },
    instrumentationOptions: {
      fetchInstrumentationOptions: { applyCustomAttributesOnSpan: (span) => span.setAttribute('app.screen', 'cart') },
    },
  },
});

// After the tracing chunk has loaded; getOTEL() is undefined before that.
const tracer = faro.api.getOTEL()?.trace.getTracer('cart');
await tracer?.startActiveSpan('checkout', async (span) => {
  try { await fetch('/api/checkout', { method: 'POST' }); } finally { span.end(); }
});
```

The template sets the trace origins itself, in the fetch and XHR options too, and takes no
replacement `instrumentations` or `spanProcessor`: both would skip that list or the scrubber.

`startActiveSpan` makes the fetch span a child, so `checkout`, the request and the server's span
are one trace.

**Server-Timing.** A page load and its images, scripts and styles have no `traceparent`. When the
server adds its span to the response, Faro puts `traceID` and `spanID` on the
`faro.performance.navigation` and `faro.performance.resource` events:

```http
Server-Timing: traceparent;desc="00-<trace-id>-<span-id>-01"
Timing-Allow-Origin: https://app.example.com
```

`Timing-Allow-Origin` is needed for another origin. Don't cache that header: a cached response
would name an old trace.

Faro 2.18 also has a `routing` option that sends spans to different instances on a
micro-frontend page; it was not tested here.

## Own OpenTelemetry-JS provider

Use it when the app already runs OpenTelemetry in the browser, or needs other instrumentations,
processors or samplers. Turn the template's tracing off and hand Faro the APIs, so spans go out
through Faro (and its scrubber) to `faro.receiver`:

```ts
import { FaroMetaAttributesSpanProcessor, FaroTraceExporter, FaroUserActionSpanProcessor } from '@grafana/faro-web-tracing';
import { context, trace } from '@opentelemetry/api';
import { registerInstrumentations } from '@opentelemetry/instrumentation';
import { FetchInstrumentation } from '@opentelemetry/instrumentation-fetch';
import { resourceFromAttributes } from '@opentelemetry/resources';
import { BatchSpanProcessor, WebTracerProvider } from '@opentelemetry/sdk-trace-web';

const rum = await startRum(cfg, { tracing: false });
if (rum) {
  const provider = new WebTracerProvider({
    resource: resourceFromAttributes({
      'service.name': cfg.service.name,
      'service.version': cfg.service.version,
      'deployment.environment.name': cfg.service.environment,
    }),
    spanProcessors: [
      new FaroUserActionSpanProcessor(
        new FaroMetaAttributesSpanProcessor(new BatchSpanProcessor(new FaroTraceExporter({ api: rum.api })), rum.metas)),
    ],
  });
  provider.register();
  registerInstrumentations({
    tracerProvider: provider,
    instrumentations: [new FetchInstrumentation({
      ignoreUrls: [/\/collect$/], // never trace the telemetry itself
      propagateTraceHeaderCorsUrls: [/^https:\/\/api\.example\.com(\/|$)/], // exact origins only
    })],
  });
  rum.api.initOTEL(trace, context);
}
```

`FaroMetaAttributesSpanProcessor` adds `session.id` and the user attributes (the scrubber drops
the email and the names), `FaroUserActionSpanProcessor` ties spans to user actions, and
`FaroTraceExporter` also writes the `faro.tracing.fetch` events the dashboard reads. Use the OpenTelemetry versions
`@grafana/faro-web-tracing` depends on.

## Micro-frontends

One page, several teams. The shell runs the full instrumentation, because errors, console,
web vitals and fetches belong to the page and can only be captured once. Each micro-frontend
gets an isolated instance that reports only what it pushes, under its own `app_name`:

```ts
import { SessionInstrumentation, ViewInstrumentation } from '@grafana/faro-web-sdk';

const widget = await startRum(
  { ...cfg, service: { ...cfg.service, name: 'cart-widget', version: '2.0.0' } },
  { view: 'cart', webInstrumentations: [new SessionInstrumentation(), new ViewInstrumentation()], faro: { isolate: true }, tracing: false },
);
widget?.api.pushEvent('item_added');
```

- Use the returned instance. The imported `faro` object and `setRumUser` stay the shell's. An
  isolated instance takes only the `userId` it is given; on sign-out call its `api.resetUser()`.
- Both share the session id, so the records join.
- A second instance with the **full** web instrumentations records every page error twice.
- A global error thrown by a micro-frontend's code lands in the shell's app. Each team catches
  its own and calls `widget.api.pushError`.

## Script tag

For an app with no bundler (server-rendered pages, an old front end). Build one file once, in any
CI job or image stage, from [`script-tag.ts`](../../assets/js/faro/script-tag.ts) and the other
templates:

```sh
npm install @grafana/faro-web-sdk@2.18.0 @grafana/faro-web-tracing@2.18.0 @grafana/faro-transport-otlp-http@2.18.0 esbuild
npx esbuild script-tag.ts --bundle --minify --format=iife --global-name=FaroRum --target=es2020 --outfile=faro-rum.js
```

```html
<script src="/rum/faro-rum.js" data-config="/rum/observability.json" defer></script>
```

- `data-config` names the runtime JSON; the same file format as a single-page app's.
- Views follow the History API, with numbers and ids in the path replaced by `:id`.
- After sign-in: `window.FaroRum.setUser('<opaque id>')`; on sign-out, `window.FaroRum.setUser()`.
  Custom signals: `window.faro.api.pushEvent(…)`.
- About 115 KB gzip, tracing included, since one file can't be split. It is external, so a
  `script-src 'self'` policy allows it.
- Errors thrown before it has read its config are lost.

## Injection by a reverse proxy

When the app's HTML can't be edited either, nginx adds the tag, serves the file and takes the
telemetry on the same origin (transport `proxy`, `"endpoint": "/telemetry/faro/collect"`):

```nginx
location / {
  proxy_pass http://app;
  proxy_set_header Host $http_host;
  proxy_set_header Accept-Encoding "";  # sub_filter can't edit a compressed response
  sub_filter '</head>' '<script src="/rum/faro-rum.js" data-config="/rum/observability.json" defer></script></head>';
  sub_filter_once on;
}
location /rum/ { alias /srv/rum/; include /etc/nginx/mime.types; }
```

The `/telemetry/faro/collect` location is the hardened one in
[workloads/spa.md](../workloads/spa.md#the-proxy-transport-proxy). Turn compression back on
towards the browser with `gzip on` and `gzip_types` in this server. HTML served from a CDN cache or without a
literal `</head>` isn't rewritten: check the page source after deploying.

## Source maps in CI

`faro.receiver` turns minified stack frames back into source lines from maps on its own disk,
one directory per release. Build maps hidden, then run
[`sourcemaps.sh`](../../assets/js/faro/sourcemaps.sh) before the image or static files are
published, so no map is served:

```sh
sh sourcemaps.sh dist rum-maps "$VERSION"   # moves dist/**/*.map to rum-maps/$VERSION/
```

```alloy
sourcemaps {
  download = false
  location {
    minified_path_prefix = "https://app.example.com/"
    path                 = "/var/lib/sourcemaps/{{ .Release }}/"
  }
}
```

The script also deletes compressed copies of maps (`.map.gz`, `.br`, `.zst`) from the build.

`$VERSION` must equal the page's `service.version` (Faro's `app.release`). Ship `rum-maps/` to
the volume Alloy reads (a CI artifact, then whatever delivers files in that cluster), and keep
the last few releases: open tabs still run them.

## Content security policy

Faro reports violations as `event_name=securitypolicyviolation`. Roll a policy out in two steps:

1. Send `Content-Security-Policy-Report-Only` with the policy you want, including the receiver
   origin and the API origins in `connect-src`. Nothing is blocked; violations arrive with
   `event_data_disposition=report`.
2. When the query below shows only things you mean to block, send it as
   `Content-Security-Policy`.

```logql
sum by (event_data_effectiveDirective, event_data_blockedURI) (
  count_over_time({app_name="web", kind="event"} |= "securitypolicyviolation" | logfmt [24h]))
```

An enforced policy that leaves the receiver out of `connect-src` blocks RUM itself, and then
nothing reports it. That is why the report-only step comes first.

[Documentation index](../README.md)
