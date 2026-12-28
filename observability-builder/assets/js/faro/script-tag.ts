// For an app that can't bundle. esbuild turns this and the other templates into one file,
// faro-rum.js, which a <script> tag (or a reverse proxy) adds to the page. Settings come from the
// JSON named by the tag's data-config attribute (default /observability.json).
import { faro } from '@grafana/faro-web-sdk';
import { fetchRumConfig } from './config';
import { setRumUser, startRum } from './init';

// window.FaroRum.setUser(id?): the opaque id after sign-in, nothing after sign-out.
export const setUser = setRumUser;

// /orders/77 and /orders/78 are one view: numbers, UUIDs and long hex ids become :id.
const ID_SEGMENT = /\/(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,})(?=\/|$)/gi;
const viewOf = (path: string): string => path.replace(ID_SEGMENT, '/:id');

// No framework router to hook: the view follows the History API.
function followViews(): void {
  const update = () => {
    const name = viewOf(location.pathname);
    if (faro.api.getView()?.name !== name) faro.api.setView({ name });
  };
  for (const method of ['pushState', 'replaceState'] as const) {
    const original = history[method];
    history[method] = function (this: History, ...args: Parameters<History['pushState']>) {
      original.apply(this, args);
      update();
    };
  }
  window.addEventListener('popstate', update);
}

const path = (document.currentScript as HTMLScriptElement | null)?.dataset.config;

void fetchRumConfig(path).then(async (config) => {
  if (!config) return;
  const started = await startRum(config, {
    view: viewOf(location.pathname),
    faro: { pageTracking: { generatePageId: (page) => viewOf(page.pathname) } },
  });
  if (started) followViews();
});
