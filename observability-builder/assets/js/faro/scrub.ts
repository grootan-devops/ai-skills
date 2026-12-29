// beforeSend scrubber: the last step before a Faro item leaves the page. It covers the meta, the
// payload and the attributes Faro copies onto spans (user.*, session.*). It fails closed: an item
// it can't scrub is dropped, never sent raw.
import type { TransportItem } from '@grafana/faro-web-sdk';

const SECRET_KEY = /pass(word|wd)?|secret|token|api[_-]?key|authori[sz]ation|cookie|credential|private[_-]?key|card|cvv|cvc/i;
// Personal data Faro can carry under these names (meta.user, span attributes, event attributes):
// dropped, not masked. user.id and user.hash stay (opaque).
const DROP_KEY = /^(user|enduser)[._](email|name|username|full_?name|phone)$/i;
const USER_DROP = ['email', 'username', 'fullName', 'attributes'] as const;
const EMAIL = /([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@|%40)([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;
const BEARER = /\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}/gi;
const JWT = /\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g;
const LONG_SECRET = /\b(?=[A-Za-z0-9+/_-]*\d)(?=[A-Za-z0-9+/_-]*[A-Za-z])[A-Za-z0-9+/_-]{32,}={0,2}/g;
// A URL, or an absolute path of two or more segments. "/" separates words there, so each segment
// is judged alone: as one run, "/api/v1/organizations/settings" reads as a long token. Everywhere
// else "/" stays part of the run (base64 secrets carry it), and so does a path holding "+" or "=".
// A URL ends at ";", "," or "|", so a key written after one is judged as ordinary text.
const URL_OR_PATH = /(https?:\/\/[^\s"'<>;,|]+|(?<![^\s"'([<{=,])\/[\w.~%@:-]+(?:\/[\w.~%@:-]*)+(?![^\s"')\]>}?#,;]))/g;
// Inside a URL or path a shorter token counts too: 20 or more characters with upper case, lower
// case and digits, or 20 or more hex digits. A file name is left alone: "." and a short lower-case
// extension, which a dotted signed token doesn't have.
const SEGMENT_SECRET = /(?<![\w-])(?=[\w-]*\d)(?=[\w-]*[A-Za-z])(?:(?=[\w-]*[a-z])(?=[\w-]*[A-Z])[\w-]{20,}|[0-9a-f]{20,})(?![\w-]|\.[a-z][a-z0-9]{0,6}(?![\w-]))/g;
// 13-19 digits, optionally grouped by spaces or dashes, not part of a decimal or a longer number.
const CARD = /(?<![\d.])\d(?:[ -]?\d){12,18}(?![\d.])/g;
// A URL, or a path with its query. The path is consumed even without one, so a long run of "/" is
// read once and not again from every "/". It stops at a URL nested in it, which is its own match.
const URL_IN_TEXT = /(\bhttps?:\/\/[^\s"'<>]+|\/(?!\/)(?:(?!https?:\/\/)[^\s"'<>?#])*(?:\?[^\s"'<>]+)?)/g;
// Identifiers (trace, span, session, user ids) look like tokens or card numbers.
const ID_KEY = /(^|[._-])(id|ids|hash)$|traceid|spanid|parentspanid/i;
// A version, release or commit is often a full git SHA, which reads as a token. Only a value that
// ends in one is let through; any other text under these names is scrubbed like the rest.
const REVISION_KEY = /(^|[._-])(version|release|githash|commit|commit_?sha|bundleid)$|^fingerprint$/i;
const FULL_SHA = /^[\w.+-]*\b(?:[0-9a-f]{40}|[0-9a-f]{64})$/i;
// Timings, sizes and counts are numbers sent as strings; timestamps and OTLP ids too.
const KEEP_KEY = /unixnano$|^timestamp$|^(traceid|spanid|parentspanid)$|(time|duration|delay|size|count)$|(^|[._-])(ms|ns)$/i;
// startMs, elapsedNs. Case matters: "items" and "params" are not units.
const CAMEL_UNIT = /[a-z](Ms|Ns)$/;
// OTLP AnyValue fields: they inherit the attribute's name.
const OTLP_VALUE = new Set(['value', 'stringValue', 'arrayValue', 'kvlistValue', 'values']);
const MAX_DEPTH = 12;

export interface ScrubOptions {
  allowedQueryParams?: string[];
}

// j***@example.com: the shared masking rule for emails (data-model.md, PII masking).
export const maskEmail = (text: string): string => text.replace(EMAIL, '$1***$2$3');

function luhn(digits: string): boolean {
  let sum = 0;
  for (let i = 0; i < digits.length; i++) {
    let d = Number(digits[digits.length - 1 - i]);
    if (i % 2 === 1) d = d * 2 > 9 ? d * 2 - 9 : d * 2;
    sum += d;
  }
  return sum % 10 === 0;
}

export function sanitizeUrl(raw: string, allowed: ReadonlySet<string>): string {
  try {
    const absolute = /^[a-z][a-z0-9+.-]*:/i.test(raw);
    const url = new URL(raw, 'http://relative.invalid');
    url.hash = '';
    url.username = '';
    url.password = '';
    for (const key of [...url.searchParams.keys()]) if (!allowed.has(key)) url.searchParams.delete(key);
    const out = url.toString();
    return absolute ? out : out.replace('http://relative.invalid', '');
  } catch {
    return raw.split(/[?#]/)[0];
  }
}

const redactRuns = (text: string): string => text.replace(LONG_SECRET, '[redacted]');
// The query and fragment are left out: what is still there was allowed by name.
const redactSegment = (segment: string): string => {
  const [head] = segment.split(/[?#]/, 1);
  return redactRuns(head.replace(SEGMENT_SECRET, '[redacted]') + segment.slice(head.length));
};

// split() on a capturing pattern leaves the URLs and paths at the odd positions.
const redactLong = (text: string): string =>
  text
    .split(URL_OR_PATH)
    .map((part, i) => (i % 2 ? part.split('/').map(redactSegment).join('/') : redactRuns(part)))
    .join('');

export function scrubText(text: string, allowed: ReadonlySet<string>, isId = false): string {
  const sanitize = (u: string): string => (u.startsWith('/') && !u.includes('?') ? u : sanitizeUrl(u, allowed));
  let out = text.replace(URL_IN_TEXT, sanitize).replace(BEARER, '$1 [redacted]').replace(JWT, '[redacted]');
  if (!isId) {
    out = redactLong(out.replace(CARD, (m) => (luhn(m.replace(/\D/g, '')) ? '[redacted]' : m)));
  }
  return maskEmail(out);
}

const DROPPED = Symbol('dropped');

function walk(value: unknown, allowed: ReadonlySet<string>, depth: number, key = ''): unknown {
  if (depth > MAX_DEPTH) return DROPPED;
  if (key && DROP_KEY.test(key)) return DROPPED;
  if (typeof value === 'string') {
    if (SECRET_KEY.test(key)) return '[redacted]';
    if ((KEEP_KEY.test(key) || CAMEL_UNIT.test(key)) && !/[@/?]/.test(value)) return value;
    return scrubText(value, allowed, ID_KEY.test(key) || (REVISION_KEY.test(key) && FULL_SHA.test(value)));
  }
  if (Array.isArray(value)) return value.map((v) => walk(v, allowed, depth + 1, key)).filter((v) => v !== DROPPED);
  if (value && typeof value === 'object') {
    const obj = value as Record<string, unknown>;
    // OTLP attribute { key: 'user.email', value: { stringValue: … } }: the name decides.
    const attrKey = typeof obj.key === 'string' && 'value' in obj ? obj.key : '';
    if (attrKey && DROP_KEY.test(attrKey)) return DROPPED;
    const inherited = attrKey || key;
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(obj)) {
      const next = walk(v, allowed, depth + 1, OTLP_VALUE.has(k) && inherited ? inherited : k);
      if (next !== DROPPED) out[k] = next;
    }
    return out;
  }
  return value;
}

type Dropped = {
  fingerprint?: string;
  fatal?: boolean;
  action?: { id?: string; parentId?: string; name?: string };
  context?: Record<string, string>;
  attributes?: Record<string, string>;
};

// faro.receiver (Alloy) writes a fixed set of fields and drops these. Copied into the context (event
// attributes for events), which it does write: context_fingerprint, context_fatal,
// context_action_name and context_action_id (event_data_action_name and _id on events).
function keepDropped(item: TransportItem): unknown {
  const payload = item.payload as Dropped;
  const extra: Record<string, string> = {};
  if (payload.fingerprint) extra.fingerprint = payload.fingerprint;
  if (payload.fatal) extra.fatal = 'true';
  if (payload.action?.name) extra.action_name = payload.action.name;
  // Items inside an action name it in parentId; the faro.user.action event itself in id.
  const actionId = payload.action?.parentId ?? payload.action?.id;
  if (actionId) extra.action_id = actionId;
  const type = String(item.type);
  if (type === 'trace' || Object.keys(extra).length === 0) return payload;
  const field = type === 'event' ? 'attributes' : 'context';
  // The app's own values win over the copies.
  return { ...payload, [field]: { ...extra, ...payload[field] } };
}

export function makeBeforeSend(options: ScrubOptions = {}) {
  const allowed = new Set(options.allowedQueryParams ?? []);
  return (item: TransportItem): TransportItem | null => {
    try {
      const user = item.meta.user ? { ...item.meta.user } : undefined;
      if (user) for (const k of USER_DROP) delete user[k];
      const meta = walk(user ? { ...item.meta, user } : item.meta, allowed, 0) as TransportItem['meta'] | typeof DROPPED;
      // page.id can be built from the path (generatePageId), so it is text, not an identifier.
      if (meta !== DROPPED && meta.page?.id) meta.page.id = scrubText(meta.page.id, allowed);
      const payload = walk(keepDropped(item), allowed, 0);
      if (meta === DROPPED || payload === DROPPED) return null;
      return { ...item, meta: meta as TransportItem['meta'], payload: payload as TransportItem['payload'] };
    } catch {
      return null;
    }
  };
}
